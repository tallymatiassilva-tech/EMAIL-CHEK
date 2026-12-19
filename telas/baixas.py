"""Tela: Baixas e correcoes

Gerada por criar_tela.py a partir de baixas.json.
Nao edite a mao: rode o comando de novo com o JSON ajustado.
"""
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

META = {
    "id": "baixas",
    "titulo": "Baixas e correcoes",
    "icone": "✅",
    "ordem": 30,
    "descricao": "Consulta por remessa, correcao de campos e baixa no sistema."
}
SQL = """SELECT * FROM vw_reembolsos ORDER BY numero_remessa"""
LIMITE = 1000
CHAVE = "numero_remessa"
TABELA = "reembolsos"
CAMPOS = [
    {
        "campo": "status",
        "rotulo": "Status",
        "tipo": "selecao",
        "opcoes": [
            "OK",
            "REVISAR",
            "INCOMPLETA"
        ],
        "ajuda": "Resultado da conferencia da remessa."
    },
    {
        "campo": "valor_reembolso_cliente",
        "rotulo": "Valor do reembolso",
        "tipo": "numero",
        "ajuda": "Aceita 28,47 e 28.47."
    },
    {
        "campo": "motivo_incompleta",
        "rotulo": "O que falta",
        "tipo": "texto_longo",
        "max": 300
    },
    {
        "campo": "baixa_em",
        "rotulo": "Data da baixa",
        "tipo": "texto",
        "regex": "^(\\d{2}/\\d{2}/\\d{4}|\\d{4}-\\d{2}-\\d{2})$",
        "ajuda": "DD/MM/AAAA. Deixe em branco para desfazer a baixa."
    },
    {
        "campo": "baixa_protocolo",
        "rotulo": "Protocolo",
        "tipo": "texto",
        "max": 40,
        "ajuda": "Numero do lancamento no sistema."
    },
    {
        "campo": "baixa_obs",
        "rotulo": "Observacao",
        "tipo": "texto_longo",
        "max": 300
    }
]
FILTROS = [
    {
        "campo": "numero_remessa",
        "operador": "contem",
        "rotulo": "Remessa"
    },
    {
        "campo": "status",
        "operador": "igual",
        "rotulo": "Status"
    },
    {
        "campo": "baixa",
        "operador": "igual",
        "rotulo": "Baixa"
    }
]
COLUNAS = [
    "numero_remessa",
    "status",
    "formato_guia",
    "score",
    "valor_reembolso_cliente",
    "data_vencimento",
    "motivo_incompleta",
    "baixa_em",
    "baixa_protocolo",
    "baixa_obs"
]

_DERIVADAS = {"baixa", "exportado_em"}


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


def ler():
    con = _conectar(leitura=True)
    try:
        df = pd.read_sql_query(SQL, con)
    finally:
        con.close()
    if LIMITE:
        df = df.head(LIMITE)
    return df


def _txt(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def filtrar(df, valores):
    visao = df
    for f in FILTROS:
        bruto = (valores.get(f["campo"]) or "").strip()
        if not bruto or f["campo"] not in visao.columns:
            continue
        col = visao[f["campo"]].astype(str)
        op = f.get("operador") or "contem"
        if op == "contem":
            visao = visao[col.str.contains(bruto, case=False, na=False)]
        elif op == "igual":
            visao = visao[col == bruto]
        elif op == "diferente":
            visao = visao[col != bruto]
        elif op in ("maior", "menor"):
            try:
                alvo = float(bruto.replace(",", "."))
            except ValueError:
                continue
            num = pd.to_numeric(visao[f["campo"]], errors="coerce")
            visao = visao[num > alvo] if op == "maior" else visao[num < alvo]
    return visao


def validar_entrada(spec, bruto):
    problema = None
    tipo = spec.get("tipo") or "texto"
    texto = (bruto or "").strip()

    if not texto:
        if spec.get("obrigatorio"):
            return None, "%s e obrigatorio." % spec["rotulo"]
        return None, None

    maximo = spec.get("max")
    if maximo and len(texto) > int(maximo):
        return None, "%s aceita no maximo %d caracteres." % (spec["rotulo"], maximo)

    if tipo == "numero":
        try:
            return float(texto.replace(".", "").replace(",", ".")), None
        except ValueError:
            return None, "%s precisa ser um numero." % spec["rotulo"]
    if tipo == "booleano":
        return (texto.lower() in ("1", "sim", "true", "s")), None
    if tipo == "data":
        for formato in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, formato).strftime("%Y-%m-%d"), None
            except ValueError:
                continue
        return None, "%s precisa estar em DD/MM/AAAA." % spec["rotulo"]

    padrao = spec.get("regex")
    if padrao and not __import__("re").match(padrao, texto):
        return None, "%s esta em formato invalido." % spec["rotulo"]
    return texto, None


def gravar(chave_valor, valores):
    if not TABELA or not CAMPOS:
        return 0
    conjuntos = [c["campo"] for c in CAMPOS if c["campo"] in valores]
    if not conjuntos:
        return 0
    sql = "UPDATE %s SET %s WHERE %s = ?" % (
        TABELA,
        ", ".join('"%s" = ?' % c for c in conjuntos),
        CHAVE,
    )
    params = [valores[c] for c in conjuntos] + [chave_valor]
    con = _conectar()
    try:
        n = con.execute(sql, params).rowcount
        con.commit()
        # >>> sincroniza apos gravar
        try:
            from sincronizar import apos_baixa

            st.session_state["_sinc_baixa"] = apos_baixa()
        except Exception as _e_sinc:
            st.session_state["_sinc_baixa"] = {
                "ok": False, "erros": [str(_e_sinc)]}
        return n
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _valor_inicial(row, spec):
    bruto = row.get(spec["campo"])
    if bruto in (None, ""):
        return "" if spec.get("tipo") != "data" else None
    if spec.get("tipo") == "data":
        texto = _txt(bruto)[:10]
        try:
            return datetime.strptime(texto, "%Y-%m-%d").date()
        except ValueError:
            return None
    if spec.get("tipo") == "numero":
        try:
            return float(bruto)
        except (TypeError, ValueError):
            return 0.0
    return _txt(bruto)


def _formulario(remessa, row):
    valores = {}
    erros = []
    with st.form("form_%s_%s" % (META["id"], remessa)):
        for spec in CAMPOS:
            tipo = spec.get("tipo") or "texto"
            chave_widget = "w_%s_%s_%s" % (META["id"], remessa, spec["campo"])
            ajuda = spec.get("ajuda")
            if tipo == "data":
                valores[spec["campo"]] = st.date_input(
                    spec["rotulo"], value=_valor_inicial(row, spec) or date.today(),
                    help=ajuda)
            elif tipo == "texto_longo":
                valores[spec["campo"]] = st.text_area(
                    spec["rotulo"], value=_valor_inicial(row, spec),
                    height=80, help=ajuda)
            elif tipo == "numero":
                valores[spec["campo"]] = st.number_input(
                    spec["rotulo"], value=float(_valor_inicial(row, spec) or 0.0),
                    step=0.01, format="%.2f", help=ajuda)
            elif tipo == "booleano":
                atual = str(row.get(spec["campo"]) or "").strip().lower()
                valores[spec["campo"]] = st.checkbox(
                    spec["rotulo"],
                    value=atual in ("1", "sim", "true", "s"), help=ajuda)
            elif tipo == "selecao":
                opcoes = [o for o in (spec.get("opcoes") or []) if str(o).strip()]
                atual = _txt(row.get(spec["campo"]))
                if opcoes:
                    indice = opcoes.index(atual) if atual in opcoes else 0
                    valores[spec["campo"]] = st.selectbox(
                        spec["rotulo"], opcoes, index=indice, key=chave_widget,
                        help=ajuda)
                else:
                    valores[spec["campo"]] = st.text_input(
                        spec["rotulo"], value=atual, key=chave_widget,
                        help=ajuda)
            else:
                valores[spec["campo"]] = st.text_input(
                    spec["rotulo"], value=_valor_inicial(row, spec),
                    key=chave_widget, help=ajuda)
        enviar = st.form_submit_button("Gravar", type="primary")

    if not enviar:
        return None, None

    limpos = {}
    for spec in CAMPOS:
        bruto = valores.get(spec["campo"])
        if isinstance(bruto, (date, datetime)):
            limpos[spec["campo"]] = bruto.strftime("%Y-%m-%d")
            continue
        if isinstance(bruto, bool):
            limpos[spec["campo"]] = int(bruto)
            continue
        if isinstance(bruto, (int, float)):
            limpos[spec["campo"]] = bruto
            continue
        valor, problema = validar_entrada(spec, str(bruto or ""))
        if problema:
            erros.append(problema)
            continue
        limpos[spec["campo"]] = valor
    return limpos, erros


def render(container=None):
    # >>> sincroniza apos gravar (aviso)
    _sinc = st.session_state.pop("_sinc_baixa", None)
    if _sinc:
        _alvo_sinc = container if container is not None else st
        if _sinc.get("ok"):
            _alvo_sinc.success(
                "Baixa gravada. Excel e planilha atualizados.")
        else:
            _alvo_sinc.warning(
                "Baixa gravada no banco. Sincronizacao pendente: %s"
                % "; ".join(_sinc.get("erros") or []))
    alvo = container or st
    alvo.subheader(META["titulo"])
    if META.get("descricao"):
        alvo.caption(META["descricao"])

    try:
        df = ler()
    except Exception as e:
        alvo.error("Falha ao ler o banco: %s" % e)
        return

    if df.empty:
        alvo.info("Nenhum registro.")
        return

    filtros = {}
    if FILTROS:
        cols = st.columns(min(len(FILTROS), 4))
        for i, f in enumerate(FILTROS):
            with cols[i % len(cols)]:
                opcoes = None
                if f.get("operador") == "igual" and f["campo"] in df.columns:
                    opcoes = sorted(df[f["campo"]].dropna().astype(str).unique())
                if opcoes:
                    filtros[f["campo"]] = st.selectbox(
                        f["rotulo"], ["Todos"] + list(opcoes),
                        key="flt_%s_%s" % (META["id"], f["campo"]))
                    if filtros[f["campo"]] == "Todos":
                        filtros[f["campo"]] = ""
                else:
                    filtros[f["campo"]] = st.text_input(
                        f["rotulo"], key="flt_%s_%s" % (META["id"], f["campo"]))

    visao = filtrar(df, filtros)
    alvo.caption("%d de %d registros" % (len(visao), len(df)))

    colunas = [c for c in COLUNAS if c in visao.columns] or list(visao.columns)
    st.dataframe(visao[colunas], use_container_width=True, hide_index=True,
                 height=380)

    if not CAMPOS or not CHAVE or CHAVE not in visao.columns:
        return
    if visao.empty:
        return

    alvo.divider()
    alvo.markdown("**Editar registro**")
    rotulos = {str(r): str(r) for r in visao[CHAVE]}
    escolhido = alvo.selectbox("Registro", list(rotulos), key="sel_%s" % META["id"])
    linha = visao[visao[CHAVE].astype(str) == escolhido].iloc[0].to_dict()

    valores, erros = _formulario(escolhido, linha)
    if valores is None:
        return

    for e in erros:
        alvo.error(e)
    if erros:
        return

    if not valores:
        alvo.info("Nada para gravar.")
        return

    try:
        n = gravar(escolhido, valores)
    except Exception as e:
        alvo.error("Falha ao gravar: %s" % e)
        return

    alvo.success("%d registro(s) atualizado(s): %s" % (n, escolhido))
    st.rerun()
