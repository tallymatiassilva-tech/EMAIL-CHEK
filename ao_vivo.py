"""Painel ao vivo + filtro, edicao e gravacao. v2

DUAS ABAS
  [ Ao vivo ]                  leitura, atualiza a cada 5 s
  [ Filtrar, editar e gravar ] sem auto-refresh, tabela editavel

POR QUE SEPARAR AS ABAS
  st.data_editor dentro de um fragment com run_every rerenderiza a cada
  5 s e apaga o que o usuario esta digitando. Por isso a edicao fica
  fora do fragment.

GRAVACAO
  So grava o que voce mudou: compara linha a linha, coluna a coluna, e
  envia apenas as diferencas. Um unico commit.

COLUNAS PROTEGIDAS
  Chave, caminhos e colunas derivadas nao sao editaveis. Aparecem na
  tabela, mas travadas. O resto e editavel.

TRILHA
  Se voce rodou migrar_baixa.py, os triggers registram cada alteracao
  automaticamente. Se nao rodou, a edicao funciona igual, sem trilha.

USO
    from ao_vivo import painel_ao_vivo
    painel_ao_vivo()
"""
import math
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

INTERVALO = "5s"
PASTA_EXPORT = Path("exports")
ARQUIVO_EXPORT = PASTA_EXPORT / "reembolsos_atual.xlsx"

PROTEGIDAS_EXATAS = {"id", "baixa", "exportado_em", "criado_em",
                     "atualizado_em"}
PROTEGIDAS_PREFIXO = ("caminho_", "arquivo_")

_FRAG = getattr(st, "fragment", None) or getattr(st, "experimental_fragment", None)


# ---------------------------------------------------------------- banco
def _caminho_db():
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
    p = _caminho_db()
    if leitura:
        con = sqlite3.connect("file:%s?mode=ro" % p.as_posix(),
                              uri=True, timeout=15)
    else:
        con = sqlite3.connect(str(p), timeout=15)
    con.row_factory = sqlite3.Row
    return con


def _ler(sql, params=()):
    con = _conectar(leitura=True)
    try:
        return pd.read_sql_query(sql, con, params=params)
    finally:
        con.close()


def _tabela():
    try:
        return _ler("SELECT * FROM vw_reembolsos")
    except Exception:
        return _ler("SELECT * FROM reembolsos")


# ---------------------------------------------------------------- texto
def _txt(v):
    """Normaliza para comparar: None, NaN, '' e 'nan' viram ''."""
    if v is None:
        return ""
    if isinstance(v, float) and math.isnan(v):
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat", "n/a") else s


def _valor_sql(v):
    if _txt(v) == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    return str(v).strip()


# ---------------------------------------------------------------- filtros
def _filtros(df, prefixo):
    """Aplica os filtros e devolve a visao. Prefixo separa os widgets de
    cada aba, para nao compartilharem estado."""
    if df.empty:
        return df

    c1, c2, c3 = st.columns([2, 1, 1])
    with c1:
        busca = st.text_input("Buscar por remessa", key="busca_" + prefixo,
                              placeholder="parte do numero")
    with c2:
        col_status = "status" if "status" in df.columns else None
        opcoes = (["Todos"] + sorted(df[col_status].dropna().astype(str).unique())
                  if col_status else ["Todos"])
        status = st.selectbox("Status", opcoes, key="st_" + prefixo)
    with c3:
        opcoes_b = (["Todas", "Sem baixa", "Baixadas"]
                    if "baixa" in df.columns else ["Todas"])
        baixa = st.selectbox("Baixa", opcoes_b, key="bx_" + prefixo)

    visao = df
    if busca and busca.strip():
        alvo = busca.strip()
        cols = [c for c in ("numero_remessa",) if c in df.columns]
        if cols:
            visao = visao[visao[cols[0]].astype(str).str.contains(alvo, na=False)]
    if status != "Todos" and col_status:
        visao = visao[visao[col_status].astype(str) == status]
    if baixa == "Sem baixa" and "baixa" in visao.columns:
        visao = visao[visao["baixa"] != "SIM"]
    elif baixa == "Baixadas" and "baixa" in visao.columns:
        visao = visao[visao["baixa"] == "SIM"]

    st.caption("%d de %d remessas" % (len(visao), len(df)))
    return visao


# ---------------------------------------------------------------- aba 1
def _desenhar_vivo():
    try:
        df = _tabela()
    except Exception as e:
        st.error("Falha ao ler o banco: %s" % e)
        return

    agora = datetime.now().strftime("%H:%M:%S")
    total = len(df)
    tem = "baixa" in df.columns
    baixadas = int((df["baixa"] == "SIM").sum()) if tem else 0

    c1, c2, c3 = st.columns(3)
    c1.metric("Remessas", total)
    c2.metric("Baixadas", baixadas if tem else "—")
    c3.metric("Sem baixa", total - baixadas if tem else "—")
    st.caption(("Leitura as %s · atualiza a cada %s" % (agora, INTERVALO))
               if _FRAG else
               ("Leitura as %s · recarregue a pagina" % agora))

    visao = _filtros(df, "vivo")
    st.dataframe(visao, use_container_width=True, hide_index=True, height=420)


def _decorar():
    if _FRAG is None:
        return None
    try:
        return _FRAG(run_every=INTERVALO)
    except TypeError:
        try:
            return _FRAG()
        except Exception:
            return None


_dec = _decorar()
_vivo = _dec(_desenhar_vivo) if _dec else _desenhar_vivo


# ---------------------------------------------------------------- aba 2
def _editaveis(df, chave):
    livres = []
    for c in df.columns:
        if c == chave or c in PROTEGIDAS_EXATAS:
            continue
        if any(c.startswith(p) for p in PROTEGIDAS_PREFIXO):
            continue
        livres.append(c)
    return livres


def _config(df, chave, livres):
    cfg = {}
    for c in df.columns:
        if c not in livres:
            cfg[c] = st.column_config.Column(c, disabled=True,
                                             help="Coluna protegida")
        elif pd.api.types.is_numeric_dtype(df[c]) \
                and not pd.api.types.is_bool_dtype(df[c]):
            cfg[c] = st.column_config.NumberColumn(c, format="%.2f")
        else:
            cfg[c] = st.column_config.TextColumn(c, max_chars=200)
    return cfg


def _exportar():
    PASTA_EXPORT.mkdir(exist_ok=True)
    df = _tabela()
    df["exportado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    try:
        ev = _ler("SELECT * FROM eventos ORDER BY id")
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


def _aplicar(chave, alteracoes):
    """Grava as diferencas em uma unica transacao."""
    if not alteracoes:
        return 0
    con = _conectar()
    try:
        cur = con.cursor()
        for remessa, campo, valor in alteracoes:
            cur.execute(
                'UPDATE reembolsos SET "%s" = ? WHERE "%s" = ?' % (campo, chave),
                (valor, remessa))
        con.commit()
        return len(alteracoes)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _editor():
    try:
        df = _tabela()
    except Exception as e:
        st.error("Falha ao ler o banco: %s" % e)
        return
    if df.empty:
        st.info("Nenhuma remessa no banco.")
        return

    chave = "numero_remessa" if "numero_remessa" in df.columns else df.columns[0]

    st.session_state.setdefault("edicao_versao", 0)
    versao = st.session_state["edicao_versao"]

    topo1, topo2 = st.columns([1, 3])
    with topo1:
        if st.button("Recarregar do banco", use_container_width=True,
                     help="Descarta o que esta na tela e le de novo"):
            st.session_state["edicao_versao"] += 1
            st.rerun()
    with topo2:
        st.caption("Edite as celulas e clique em Gravar. So o que mudou "
                   "vai para o banco.")

    visao = _filtros(df, "edit")
    if visao.empty:
        st.info("Nenhuma remessa com esses filtros.")
        return

    livres = _editaveis(df, chave)
    st.caption("Editaveis: %s · travadas: chave, caminhos e derivadas"
               % ", ".join(livres[:8]) + ("…" if len(livres) > 8 else ""))

    editado = st.data_editor(
        visao,
        key="editor_%s_%d" % (chave, versao),
        use_container_width=True,
        hide_index=True,
        height=430,
        num_rows="fixed",
        column_config=_config(visao, chave, livres),
    )

    # diferencas
    alteracoes = []
    detalhe = []
    for i in visao.index:
        for c in livres:
            velho = visao.at[i, c]
            novo = editado.at[i, c] if i in editado.index else velho
            if _txt(velho) != _txt(novo):
                alteracoes.append((visao.at[i, chave], c, _valor_sql(novo)))
                detalhe.append({"remessa": visao.at[i, chave], "campo": c,
                                "antes": _txt(velho), "depois": _txt(novo)})

    if not alteracoes:
        st.caption("Nenhuma alteracao pendente.")
        return

    st.warning("%d alteracao(oes) nao gravada(s)." % len(alteracoes))
    with st.expander("Ver o que vai mudar", expanded=True):
        st.dataframe(pd.DataFrame(detalhe), use_container_width=True,
                     hide_index=True, height=min(300, 40 + 35 * len(detalhe)))

    c1, c2 = st.columns([2, 2])
    with c1:
        refazer = st.checkbox("Atualizar a planilha ao gravar",
                              value=False, key="exp_" + str(versao))
    with c2:
        gravar = st.button("Gravar alteracoes", type="primary",
                           use_container_width=True)

    if not gravar:
        return

    try:
        n = _aplicar(chave, alteracoes)
    except Exception as e:
        st.error("Falha ao gravar: %s" % e)
        return

    st.session_state["edicao_versao"] += 1
    st.session_state["gravado"] = "%d alteracao(oes) gravada(s)." % n
    if refazer:
        try:
            p = _exportar()
            st.session_state["gravado"] += " Planilha: %s" % Path(p).name
        except Exception as e:
            st.session_state["gravado"] += " Planilha falhou: %s" % e
    st.rerun()


# ---------------------------------------------------------------- publico
def painel_ao_vivo():
    """Ao vivo, filtro, edicao e gravacao."""
    st.subheader("Tudo que esta gravado")

    aviso = st.session_state.pop("gravado", None)
    if aviso:
        st.success(aviso)

    aba1, aba2 = st.tabs(["Ao vivo", "Filtrar, editar e gravar"])
    with aba1:
        _vivo()
    with aba2:
        _editor()
