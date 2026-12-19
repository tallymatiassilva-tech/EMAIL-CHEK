"""Planilha de reembolsos no Google Drive: ler, editar e gravar.

PREREQUISITO
    pip install gspread google-auth

CREDENCIAL
    .streamlit/google_service_account.json  ou  st.secrets["gcp_service_account"]
    A planilha precisa estar compartilhada como Editor com o client_email
    que aparece dentro do JSON.

FUNCOES
    disponivel()          credencial e planilha acessiveis? devolve (bool, motivo)
    ler(aba)              DataFrame com o conteudo da aba
    gravar(df, aba)       reescreve a aba inteira, limpando sobras
    tela_planilha()       bloco pronto para o Streamlit

CACHE
    Leitura com ttl de 20 s. Gravar invalida o cache.
"""
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

ESCOPOS = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

ARQ_CRED = Path(".streamlit") / "google_service_account.json"
ID_PADRAO = ""          # cole o ID da planilha aqui, ou use st.secrets["planilha"]["id"]
ABA_PADRAO = "reembolsos"
LIMITE_XLSX = 40000


# ---------------------------------------------------------------- credencial
def _info_credencial():
    if ARQ_CRED.is_file():
        try:
            return json.loads(ARQ_CRED.read_text(encoding="utf-8")), str(ARQ_CRED)
        except Exception as e:
            return None, "credencial ilegivel: %s" % e
    try:
        d = dict(st.secrets["gcp_service_account"])
        if d:
            return d, "st.secrets"
    except Exception:
        pass
    return None, ("credencial ausente. Salve o JSON em %s ou defina "
                  "st.secrets['gcp_service_account']." % ARQ_CRED)


def email_servico():
    info, _ = _info_credencial()
    return (info or {}).get("client_email", "")


def id_planilha():
    if ID_PADRAO.strip():
        return ID_PADRAO.strip()
    try:
        return str(st.secrets["planilha"]["id"]).strip()
    except Exception:
        return ""


@st.cache_resource(show_spinner=False)
def _cliente():
    import gspread
    from google.oauth2.service_account import Credentials

    info, _ = _info_credencial()
    if not info:
        raise RuntimeError("credencial ausente")
    return gspread.authorize(
        Credentials.from_service_account_info(info, scopes=ESCOPOS))


@st.cache_resource(show_spinner=False)
def _planilha(chave):
    return _cliente().open_by_key(chave)


def abas():
    return [w.title for w in _planilha(id_planilha()).worksheets()]


def disponivel():
    info, motivo = _info_credencial()
    if not info:
        return False, motivo
    if not id_planilha():
        return False, ("ID da planilha nao definido. Preencha ID_PADRAO em "
                       "planilha_drive.py ou st.secrets['planilha']['id'].")
    try:
        _planilha(id_planilha()).title
    except Exception as e:
        pista = (" Compartilhe a planilha como Editor com %s"
                 % email_servico()) if email_servico() else ""
        return False, "Nao consegui abrir a planilha: %s.%s" % (e, pista)
    return True, "ok"


# ---------------------------------------------------------------- dados
@st.cache_data(show_spinner=False, ttl=20)
def ler(aba=ABA_PADRAO, chave=""):
    chave = chave or id_planilha()
    valores = _planilha(chave).worksheet(aba).get_all_values()
    if not valores:
        return pd.DataFrame()

    cabecalho = [c.strip() or "coluna_%d" % (i + 1)
                 for i, c in enumerate(valores[0])]
    largura = len(cabecalho)
    corpo = [(linha + [""] * largura)[:largura] for linha in valores[1:]]
    return pd.DataFrame(corpo, columns=cabecalho)


def _texto(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def gravar(df, aba=ABA_PADRAO, chave=""):
    chave = chave or id_planilha()
    ws = _planilha(chave).worksheet(aba)

    dados = [list(df.columns)]
    dados += [[_texto(v) for v in linha] for linha in df.itertuples(index=False)]

    antes = ws.get_all_values()
    try:
        ws.update(values=dados, range_name="A1",
                  value_input_option="USER_ENTERED")
    except TypeError:
        ws.update("A1", dados, value_input_option="USER_ENTERED")

    sobra = len(antes) - len(dados)
    if sobra > 0:
        ws.batch_clear(["A%d:ZZ%d" % (len(dados) + 1, len(antes))])

    ler.clear()
    return len(dados) - 1


def do_banco():
    """DataFrame lido do SQLite local, respeitando a view se existir."""
    import database as db

    sql = "SELECT * FROM vw_reembolsos"
    try:
        with db.cursor() as cur:
            cur.execute(sql)
            return pd.DataFrame([dict(r) for r in cur.fetchall()])
    except Exception:
        with db.cursor() as cur:
            cur.execute("SELECT * FROM reembolsos")
            return pd.DataFrame([dict(r) for r in cur.fetchall()])


# ---------------------------------------------------------------- tela
GUIA = """
Para o app gravar na planilha ele precisa de uma credencial propria.

1. Acesse console.cloud.google.com e crie um projeto.
2. Em APIs e servicos, ative **Google Sheets API** e **Google Drive API**.
3. Em IAM, Contas de servico, crie uma conta. Nome livre.
4. Nela, Chaves, Adicionar chave, JSON. O arquivo baixa.
5. Salve o arquivo como `.streamlit/google_service_account.json`.
6. Abra o JSON e copie o valor de `client_email`.
7. Na planilha do Drive, Compartilhar, cole esse e-mail como **Editor**.
8. Copie o ID da planilha da URL e preencha `ID_PADRAO` no modulo.
"""


def _download_xlsx(df):
    if len(df) > LIMITE_XLSX:
        st.caption("Acima de %d linhas use a propria planilha do Drive."
                   % LIMITE_XLSX)
        return
    buffer = Path("exports")
    buffer.mkdir(exist_ok=True)
    alvo = buffer / "reembolsos_%s.xlsx" % datetime.now().strftime("%Y%m%d_%H%M%S")
    df.to_excel(alvo, index=False)
    st.download_button("Baixar %s" % alvo.name, data=alvo.read_bytes(),
                       file_name=alvo.name,
                       mime="application/vnd.openxmlformats-officedocument"
                            ".spreadsheetml.sheet")


def tela_planilha():
    st.subheader("Planilha no Google Drive")

    ok, motivo = disponivel()
    if not ok:
        st.error(motivo)
        email = email_servico()
        if email:
            st.info("Compartilhe a planilha como Editor com: %s" % email)
        with st.expander("Como configurar", expanded=not email):
            st.markdown(GUIA)
        return

    st.session_state.setdefault("grade_versao", 0)

    topo = st.columns([1, 1, 1])
    if topo[0].button("Carregar do Drive", use_container_width=True):
        st.session_state["grade"] = ler()
        st.session_state["grade_origem"] = "Google Drive"
        st.rerun()
    if topo[1].button("Gerar do banco", use_container_width=True):
        try:
            st.session_state["grade"] = do_banco()
            st.session_state["grade_origem"] = "banco local"
        except Exception as e:
            st.error("Falha ao ler o banco: %s" % e)
            return
        st.rerun()
    with topo[2]:
        grade_atual = st.session_state.get("grade")
        if grade_atual is not None:
            _download_xlsx(grade_atual)

    grade = st.session_state.get("grade")
    if grade is None:
        st.info("Escolha uma origem: Drive para editar o que esta la, "
                "banco para partir do SQLite.")
        return

    origem = st.session_state.get("grade_origem", "?")
    st.caption("%s · %d linhas · %d colunas. Edite as celulas e clique em "
               "Salvar." % (origem, len(grade), len(grade.columns)))

    editado = st.data_editor(
        grade,
        key="grade_ed_%d" % st.session_state["grade_versao"],
        num_rows="dynamic",
        use_container_width=True,
        height=470,
        hide_index=True,
    )

    if not st.button("Salvar no Google Drive", type="primary"):
        return

    try:
        n = gravar(editado)
    except Exception as e:
        st.error("Falha ao gravar na planilha: %s" % e)
        return

    st.session_state["grade_versao"] += 1
    st.session_state["grade"] = editado
    st.session_state["grade_msg"] = "%d linhas gravadas na planilha." % n
    st.rerun()
