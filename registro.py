"""Baixa da remessa, trilha de gravacao e painel ao vivo.

FUNCOES PUBLICAS
  controle_baixa(remessa, row)   registrar / desfazer a baixa
  painel_ao_vivo()               tablelas + trilha, atualizando sozinho
  exportar_xlsx()                planilha refeita do zero, em exports/

PRINCIPIO
  O painel so le. A unica escrita aqui e a baixa, por clique explicito.
  A trilha e escrita pelos triggers do banco, nao por este modulo.
"""
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

PASTA_EXPORT = Path("exports")
ARQUIVO_EXPORT = PASTA_EXPORT / "reembolsos_atual.xlsx"
CAMPOS_BAIXA = ("baixa_em", "baixa_protocolo", "baixa_obs")

_FRAG = getattr(st, "fragment", None) or getattr(st, "experimental_fragment", None)
TEM_REFRESH = _FRAG is not None


def _decorador(intervalo):
    if _FRAG is None:
        return lambda f: f
    try:
        return _FRAG(run_every=intervalo)
    except TypeError:
        return _FRAG()


# ------------------------------------------------------------ banco
def caminho_db():
    try:
        import database as db
        for n in ("DB_PATH", "CAMINHO_DB", "db_path", "caminho_db", "ARQUIVO"):
            v = getattr(db, n, None)
            if isinstance(v, (str, Path)) and str(v).strip():
                p = Path(str(v))
                if p.is_file():
                    return p
    except Exception:
        pass
    for padrao in ("*.db", "*.sqlite", "*.sqlite3"):
        achados = sorted(Path(".").glob(padrao),
                         key=lambda p: p.stat().st_size, reverse=True)
        if achados:
            return achados[0]
    raise FileNotFoundError("banco nao encontrado")


def _conectar(leitura=False):
    p = caminho_db()
    if leitura:
        con = sqlite3.connect("file:%s?mode=ro" % p.as_posix(),
                              uri=True, timeout=15)
    else:
        con = sqlite3.connect(str(p), timeout=15)
    con.row_factory = sqlite3.Row
    return con


def _executar(sql, params=()):
    con = _conectar()
    try:
        n = con.execute(sql, params).rowcount
        con.commit()
        return n
    finally:
        con.close()


def _df(sql, params=()):
    con = _conectar(leitura=True)
    try:
        return pd.read_sql_query(sql, con, params=params)
    finally:
        con.close()


# ------------------------------------------------------------ baixa
def _fmt(txt):
    try:
        return datetime.strptime(str(txt)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return str(txt or "")


def dar_baixa(remessa, dia, protocolo="", obs=""):
    return _executar(
        "UPDATE reembolsos SET baixa_em = ?, baixa_protocolo = ?, "
        "baixa_obs = ? WHERE numero_remessa = ?",
        (str(dia), (protocolo or "").strip(), (obs or "").strip(), remessa))


def desfazer_baixa(remessa):
    return _executar(
        "UPDATE reembolsos SET baixa_em = NULL, baixa_protocolo = NULL, "
        "baixa_obs = NULL WHERE numero_remessa = ?", (remessa,))


def _form_baixa(remessa, atual, protocolo, obs):
    try:
        valor = (datetime.strptime(atual[:10], "%Y-%m-%d").date()
                 if atual else date.today())
    except Exception:
        valor = date.today()
    with st.form("baixa_%s" % remessa):
        c1, c2 = st.columns([1, 2])
        with c1:
            dia = st.date_input("Data da baixa", value=valor)
        with c2:
            proto = st.text_input("Protocolo / n. do lancamento", value=protocolo)
        texto = st.text_area("Observacao", value=obs, height=68)
        ok = st.form_submit_button("Registrar baixa", type="primary")
    if not ok:
        return
    dar_baixa(remessa, dia.isoformat(), proto, texto)
    st.session_state.pop("editar_baixa_" + str(remessa), None)
    st.session_state.mensagem = (
        "success", "Baixa registrada em %s." % dia.strftime("%d/%m/%Y"))
    st.rerun()


def controle_baixa(remessa, row):
    st.subheader("Baixa no sistema")
    if not all(c in row for c in CAMPOS_BAIXA):
        st.warning("Colunas de baixa ausentes. Rode: "
                   "python migrar_baixa.py --aplicar")
        return

    atual = str(row.get("baixa_em") or "").strip()
    protocolo = str(row.get("baixa_protocolo") or "").strip()
    obs = str(row.get("baixa_obs") or "").strip()
    chave = "editar_baixa_" + str(remessa)

    if not atual:
        _form_baixa(remessa, None, "", "")
        return

    partes = ["Baixa registrada em %s" % _fmt(atual)]
    if protocolo:
        partes.append("protocolo %s" % protocolo)
    if obs:
        partes.append(obs)
    st.success("  ·  ".join(partes))

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Desfazer baixa", use_container_width=True):
            desfazer_baixa(remessa)
            st.session_state.mensagem = ("success", "Baixa desfeita.")
            st.rerun()
    with c2:
        if st.button("Editar baixa", use_container_width=True):
            st.session_state[chave] = not st.session_state.get(chave, False)

    if st.session_state.get(chave):
        _form_baixa(remessa, atual, protocolo, obs)


# ------------------------------------------------------------ painel
@_decorador("5s")
def _bloco_ao_vivo():
    agora = datetime.now().strftime("%H:%M:%S")
    try:
        df = _df("SELECT * FROM vw_reembolsos")
    except Exception:
        try:
            df = _df("SELECT * FROM reembolsos")
        except Exception as e:
            st.error("Falha ao ler o banco: %s" % e)
            return

    total = len(df)
    baixadas = int((df.get("baixa") == "SIM").sum()) if df.get("baixa") is not None else 0

    c1, c2, c3 = st.columns(3)
    c1.metric("Remessas", total)
    c2.metric("Baixadas", baixadas)
    c3.metric("Sem baixa", total - baixadas)
    if TEM_REFRESH:
        st.caption("Leitura as %s · atualiza a cada 5 s" % agora)
    else:
        st.caption("Leitura as %s · Streamlit antigo, sem atualizacao "
                   "automatica. Recarregue a pagina." % agora)

    aba1, aba2 = st.tabs(["Remessas", "Tudo que foi gravado"])

    with aba1:
        filtro = st.radio("Mostrar", ["Todas", "Sem baixa", "Baixadas"],
                          horizontal=True, key="filtro_ao_vivo")
        visao = df
        if df.get("baixa") is not None:
            if filtro == "Sem baixa":
                visao = df[df["baixa"] != "SIM"]
            elif filtro == "Baixadas":
                visao = df[df["baixa"] == "SIM"]
        st.dataframe(visao, use_container_width=True, hide_index=True,
                     height=430)

    with aba2:
        try:
            ev = _df("SELECT quando, operacao, remessa, campo, "
                     "valor_antigo, valor_novo FROM eventos "
                     "ORDER BY id DESC LIMIT 400")
        except Exception as e:
            st.info("Trilha ainda nao existe. Rode migrar_baixa.py. (%s)" % e)
            return
        if ev.empty:
            st.info("Nenhuma alteracao registrada ainda.")
        else:
            st.dataframe(ev, use_container_width=True, hide_index=True,
                         height=430)
            st.caption("Ultimas 400 alteracoes, da mais recente para a mais antiga.")


def exportar_xlsx():
    PASTA_EXPORT.mkdir(exist_ok=True)
    try:
        df = _df("SELECT * FROM vw_reembolsos")
    except Exception:
        df = _df("SELECT * FROM reembolsos")
    df["exportado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    try:
        ev = _df("SELECT * FROM eventos ORDER BY id")
    except Exception:
        ev = pd.DataFrame()

    tmp = PASTA_EXPORT / "~tmp.xlsx"
    with pd.ExcelWriter(tmp, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name="reembolsos")
        if not ev.empty:
            ev.to_excel(w, index=False, sheet_name="eventos")

    try:
        os.replace(tmp, ARQUIVO_EXPORT)
        return ARQUIVO_EXPORT
    except PermissionError:
        carimbo = PASTA_EXPORT / ("reembolsos_%s.xlsx"
                                  % datetime.now().strftime("%Y%m%d_%H%M%S"))
        os.replace(tmp, carimbo)
        return carimbo


def _botao_exportar():
    st.divider()
    if st.button("Gerar planilha agora",
                 help="Regrava exports/reembolsos_atual.xlsx com baixa e trilha"):
        try:
            p = exportar_xlsx()
            st.session_state["xlsx_pronto"] = (str(p), p.read_bytes())
        except Exception as e:
            st.error("Falha ao exportar: %s" % e)
    pronto = st.session_state.get("xlsx_pronto")
    if pronto:
        nome, dados = pronto
        st.download_button("Baixar %s" % Path(nome).name, data=dados,
                           file_name=Path(nome).name,
                           mime="application/vnd.openxmlformats-officedocument"
                                ".spreadsheetml.sheet")
        st.caption("Tambem gravado em %s para o Excel ler." % nome)


def painel_ao_vivo():
    st.subheader("Tudo que esta gravado — ao vivo")
    _bloco_ao_vivo()
    _botao_exportar()
