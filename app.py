"""Interface Streamlit para conciliacao de reembolsos Jadlog.

Camada de tela apenas. Toda a regra de negocio fica nos modulos existentes:
outlook_reader, pipeline, export_excel, backup, reprocessar, reprocessar_fila.

ESTRUTURA DE ABAS (6, por etapa do trabalho):
1. Coletar    - anexos do Outlook
2. Conciliar  - processa as pastas baixadas
3. Painel     - dashboard, estatisticas e exportacao Excel
4. Revisar    - fila de treinamento + remessas em divergencia
5. Reprocessar- remessas e fila de treinamento
6. Sistema    - layouts treinados e backup do banco

ACESSO AO BANCO:
Todas as leituras e escritas passam por database.py (cursor, listar,
upsert_reembolso). O app nao abre conexao sqlite propria. Isso garante que
as migracoes, o controle de transacao e o upsert sejam os mesmos usados
pelo pipeline.
"""

import io
import json
import time
from pathlib import Path

import streamlit as st

import database as db
from config import DB_PATH, PASTA_ANEXOS_PADRAO

st.set_page_config(
    page_title="Conciliacao Jadlog",
    page_icon="📦",
    layout="wide",
)

# ---------------------------------------------------------------- dados


def consultar(sql: str, params: tuple = ()) -> list[dict]:
    """Leitura via database.py. Sem cache: o banco e local e rapido."""
    with db.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def executar(sql: str, params: tuple = ()) -> None:
    """Escrita via database.py, com commit automatico do context manager."""
    with db.cursor() as cur:
        cur.execute(sql, params)


def tabelas_existentes() -> list[str]:
    return [
        r["name"]
        for r in consultar(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
    ]


def mostrar_documento(caminho_str: str | None, altura: int = 420) -> None:
    """Renderiza PDF ou imagem no painel."""
    if not caminho_str:
        st.caption("Caminho nao informado.")
        return
    caminho = Path(caminho_str)
    if not caminho.exists():
        st.caption(f"Arquivo nao encontrado: {caminho.name}")
        return
    if caminho.suffix.lower() == ".pdf":
        st.pdf(caminho.read_bytes(), height=altura)
    else:
        st.image(str(caminho), width="stretch")


# ---------------------------------------------------------------- diagnostico

# Campos obrigatorios por tipo, com severidade.
# 0 = critico (valor), 1 = alto (data), 2 = medio (identificacao), 3 = baixo
CAMPOS_POR_TIPO = {
    "COMPROVANTE_REEMBOLSO": [
        ("valor_reembolso", 0, "valor"),
        ("data_reembolso", 1, "data"),
        ("cnpj_pagador", 2, "cnpj"),
        ("nome_pagador", 3, "nome"),
    ],
    "COMPROVANTE_JADLOG": [
        ("valor_pago_jadlog", 0, "valor"),
        ("data_pagamento_jadlog", 1, "data"),
        ("cnpj_pagador", 2, "cnpj"),
        ("beneficiario", 3, "nome"),
        ("autenticacao", 3, "autenticacao"),
    ],
    "GUIA_FISCAL": [
        ("valor_guia", 0, "valor"),
        ("data_emissao", 1, "data"),
        ("data_vencimento", 1, "data"),
        ("cnpj", 2, "cnpj"),
        ("numero_nf", 2, "nf"),
        ("numero_guia", 3, "guia"),
    ],
    "PLANILHA": [],
    "DESCONHECIDO": [],
}

SEVERIDADE_LABEL = {
    0: "🔴 CRITICO",
    1: "🟠 ALTO",
    2: "🟡 MEDIO",
    3: "🟢 BAIXO",
}

ROTULOS_CAMPOS = {
    "valor_reembolso": "Valor do reembolso",
    "data_reembolso": "Data do reembolso",
    "cnpj_pagador": "CNPJ",
    "nome_pagador": "Nome pagador",
    "valor_pago_jadlog": "Valor pago Jadlog",
    "data_pagamento_jadlog": "Data pagamento Jadlog",
    "beneficiario": "Beneficiario",
    "autenticacao": "Autenticacao",
    "valor_guia": "Valor da guia",
    "data_emissao": "Data de emissao",
    "data_vencimento": "Data de vencimento",
    "cnpj": "CNPJ contribuinte",
    "numero_nf": "Numero da NF",
    "numero_guia": "Numero da guia",
}

CAMPOS_NUMERICOS = {
    "valor_reembolso",
    "valor_pago_jadlog",
    "valor_guia",
}

TIPOS_DOC = [
    "GUIA_FISCAL",
    "COMPROVANTE_JADLOG",
    "COMPROVANTE_REEMBOLSO",
    "PLANILHA",
    "DESCONHECIDO",
]


def _campos_do_json(campos_json: str | None) -> dict:
    """Le o campos_json do item e devolve o dicionario de campos."""
    try:
        dados = json.loads(campos_json or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return dados.get("campos", dados) or {}


def _ler_json_bruto(campos_json: str | None) -> dict:
    """Le o campos_json inteiro, preservando texto e _rotulos."""
    try:
        dados = json.loads(campos_json or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return dados if isinstance(dados, dict) else {}


def _diagnosticar_item(item: dict) -> dict:
    """Analisa o item e devolve o diagnostico completo de campos ausentes.

    Verifica TODOS os campos obrigatorios do tipo, nao so valor e data.
    Classifica cada campo ausente por severidade.
    """
    campos = _campos_do_json(item.get("campos_json"))
    tipo = item.get("tipo_documento", "")
    obrigatorios = CAMPOS_POR_TIPO.get(tipo, [])

    ausentes = []
    detalhes = []
    for chave, sev, categoria in obrigatorios:
        valor = campos.get(chave)
        if valor in (None, "", 0, 0.0):
            ausentes.append(chave)
            detalhes.append({"campo": chave, "severidade": sev, "categoria": categoria})

    valor_ausente = any(d["categoria"] == "valor" for d in detalhes)
    data_ausente = any(d["categoria"] == "data" for d in detalhes)

    severidade = min(d["severidade"] for d in detalhes) if detalhes else 4

    categorias = {d["categoria"] for d in detalhes}
    if not ausentes:
        motivo = ""
    elif "valor" in categorias and "data" in categorias:
        motivo = "OCR corrompido: valor e data ilegiveis"
    elif "valor" in categorias:
        motivo = "Valor nao encontrado (CNPJ pode ter sido confundido com valor)"
    elif "data" in categorias:
        motivo = "Data nao encontrada (formato nao reconhecido pelo OCR)"
    elif "cnpj" in categorias:
        motivo = "CNPJ nao encontrado (documento pode estar incompleto)"
    elif "nf" in categorias:
        motivo = "Numero da NF nao encontrado"
    else:
        motivo = "Campos secundarios ausentes"

    return {
        "campos_ausentes": ausentes,
        "severidade": severidade,
        "severidade_label": SEVERIDADE_LABEL.get(severidade, "⚪ OK"),
        "valor_ausente": valor_ausente,
        "data_ausente": data_ausente,
        "motivo": motivo,
        "prioridade": severidade,
        "detalhes": detalhes,
    }


def _preparar_itens(itens: list[dict]) -> list[dict]:
    """Aplica o diagnostico a cada item e adiciona os campos derivados."""
    for i in itens:
        i["arquivo"] = Path(i["caminho_arquivo"]).name
        diag = _diagnosticar_item(i)
        i["_diag"] = diag
        i["_valor_ausente"] = diag["valor_ausente"]
        i["_data_ausente"] = diag["data_ausente"]
        i["_campos_ausentes"] = diag["campos_ausentes"]
        i["_motivo"] = diag["motivo"]
        i["_severidade"] = diag["severidade"]
        i["_severidade_label"] = diag["severidade_label"]
        i["_prioridade"] = diag["prioridade"]
    return itens


def _filtrar_itens(
    itens: list[dict],
    severidades: list[int] | None = None,
    tipos: list[str] | None = None,
    remessas: list[str] | None = None,
) -> list[dict]:
    """Filtra a lista de itens pelos criterios escolhidos."""
    resultado = itens
    if severidades:
        resultado = [i for i in resultado if i["_severidade"] in severidades]
    if tipos:
        resultado = [i for i in resultado if i["tipo_documento"] in tipos]
    if remessas:
        resultado = [i for i in resultado if i["numero_remessa"] in remessas]
    return resultado


def _render_filtros(itens: list[dict], prefixo: str) -> tuple:
    """Renderiza os tres filtros e devolve (severidades, tipos, remessas).

    prefixo: garante keys unicas no Streamlit entre telas diferentes.
    """
    col_f1, col_f2, col_f3 = st.columns(3)

    sev_opcoes = {
        "🔴 Critico (valor)": 0,
        "🟠 Alto (data)": 1,
        "🟡 Medio (CNPJ/NF)": 2,
        "🟢 Baixo (outros)": 3,
    }
    sev_escolhidas = col_f1.multiselect(
        "Severidade", list(sev_opcoes.keys()), key=f"{prefixo}_sev"
    )
    sev_filtro = [sev_opcoes[s] for s in sev_escolhidas] if sev_escolhidas else None

    tipos_disponiveis = sorted({i["tipo_documento"] for i in itens})
    tipos_filtro = (
        col_f2.multiselect(
            "Tipo de documento", tipos_disponiveis, key=f"{prefixo}_tipo"
        )
        or None
    )

    remessas_disponiveis = sorted(
        {i["numero_remessa"] for i in itens if i["numero_remessa"]}
    )
    remessas_filtro = (
        col_f3.multiselect("Remessa", remessas_disponiveis, key=f"{prefixo}_rem")
        or None
    )

    return sev_filtro, tipos_filtro, remessas_filtro


def _gerar_excel_criticos(itens: list[dict]) -> bytes:
    """Gera um Excel com os itens criticos e devolve os bytes."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError:
        raise RuntimeError("openpyxl nao instalado. Rode: pip install openpyxl")

    wb = Workbook()
    ws = wb.active
    ws.title = "Itens criticos"

    cabecalhos = [
        "Severidade",
        "ID",
        "Arquivo",
        "Tipo",
        "Remessa",
        "Confianca",
        "Campos ausentes",
        "Motivo",
    ]
    ws.append(cabecalhos)

    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(horizontal="center")

    itens_ord = sorted(itens, key=lambda x: (x["_severidade"], -x["id"]))
    for i in itens_ord:
        ws.append(
            [
                i["_severidade_label"],
                i["id"],
                i["arquivo"],
                i["tipo_documento"],
                i["numero_remessa"],
                i["confianca"],
                ", ".join(i["_campos_ausentes"]) or "-",
                i["_motivo"] or "-",
            ]
        )

    larguras = [18, 8, 45, 24, 20, 12, 40, 55]
    for idx, largura in enumerate(larguras, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = largura

    ws.freeze_panes = "A2"

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


def _listar_remessas() -> list[str]:
    """Remessas conhecidas no banco, mais recentes primeiro."""
    return [
        r["numero_remessa"]
        for r in consultar(
            "SELECT DISTINCT numero_remessa FROM reembolsos "
            "WHERE numero_remessa IS NOT NULL ORDER BY numero_remessa DESC"
        )
    ]


def _listar_fila_treinamento(incluir_resolvidos: bool = True) -> list[dict]:
    """Histórico de treinamento de layout.

    Não é a fila de revisão de remessas. Guarda documentos cujo layout foi
    ensinado ao sistema. Por padrão traz também os já resolvidos, porque
    nenhum módulo cria item novo nessa tabela hoje — mostrá-los evita uma
    tela permanentemente vazia.
    """
    filtro = "" if incluir_resolvidos else "WHERE resolvido = 0 "
    itens = consultar(
        "SELECT id, tipo_documento, numero_remessa, confianca, "
        "caminho_arquivo, campos_json, resolvido FROM fila_treinamento "
        f"{filtro}ORDER BY resolvido ASC, confianca ASC"
    )
    return _preparar_itens(itens)


def _listar_fila_pendente() -> list[dict]:
    """Compatibilidade: apenas os itens ainda não resolvidos."""
    return _listar_fila_treinamento(incluir_resolvidos=False)


# ---------------------------------------------------------------- tela

# ------------------------------------------------ controle de arquivo novo
EXT_ARQUIVO = {
    ".pdf", ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp",
    ".xlsx", ".xls", ".csv",
}

PASTAS_IGNORADAS = {
    ".git", ".venv", "venv", "env", "__pycache__", "data", "logs",
    "ui", "Tesseract-OCR", "backup", "exportacoes",
}


def _ler_controle(controle: Path) -> float:
    """Timestamp do ultimo processamento. 0.0 quando nao existe."""
    try:
        dados = json.loads(controle.read_text(encoding="utf-8").strip())
    except (OSError, ValueError, json.JSONDecodeError):
        return 0.0
    if not isinstance(dados, dict):
        return 0.0
    try:
        return float(dados.get("timestamp") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _mtime_mais_recente(pasta: Path) -> float:
    """Mtime do arquivo mais novo da pasta, so extensoes que o sistema le."""
    maior = 0.0
    try:
        for item in pasta.iterdir():
            if item.is_file() and item.suffix.lower() in EXT_ARQUIVO:
                momento = item.stat().st_mtime
                if momento > maior:
                    maior = momento
    except OSError:
        return 0.0
    return maior


def _remessas_com_arquivo_novo(raiz: Path, desde: float):
    """Remessas cujo arquivo mais novo e mais recente que `desde`."""
    novas = []
    detalhes = {}
    try:
        subpastas = sorted(x for x in raiz.iterdir() if x.is_dir())
    except OSError:
        return [], {}
    for pasta in subpastas:
        nome = pasta.name
        if nome.startswith((".", "__")) or nome in PASTAS_IGNORADAS:
            continue
        momento = _mtime_mais_recente(pasta)
        if momento <= 0:
            continue
        detalhes[nome] = momento
        if momento > desde:
            novas.append(nome)
    return sorted(novas), detalhes


def _gravar_controle(controle: Path, dados: dict) -> None:
    """Grava o timestamp do processamento. Falha nao interrompe a tela."""
    try:
        controle.parent.mkdir(parents=True, exist_ok=True)
        controle.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as e:
        st.warning(f"Nao foi possivel gravar o controle: {e}")


st.title("Conciliacao de Reembolsos — Jadlog")

abas = st.tabs(
    [
        "1. Coletar",
        "2. Conciliar",
        "3. Painel",
        "4. Revisar",
        "5. Reprocessar",
        "6. Sistema",
    ]
)

# ================================================================
# ABA 1 — COLETAR
# ================================================================
with abas[0]:
    st.subheader("Coletar anexos do Outlook")
    st.caption(f"Pasta destino dos anexos: {PASTA_ANEXOS_PADRAO}")

    try:
        from outlook_reader import coletar_todos, listar_pastas

        col_a, col_b = st.columns([1, 3])
        with col_a:
            if st.button("Carregar pastas", key="btn_listar_pastas"):
                with st.spinner("Lendo pastas do Outlook..."):
                    try:
                        pastas = listar_pastas()
                        st.session_state["pastas"] = pastas
                        if not pastas:
                            st.warning(
                                "Nenhuma pasta retornada. "
                                "Verifique se o Outlook esta aberto."
                            )
                    except Exception as e:
                        st.session_state["pastas"] = []
                        st.error(f"Falha ao listar pastas: {e}")

        with col_b:
            if st.button("Limpar lista", key="btn_limpar_pastas"):
                st.session_state.pop("pastas", None)
                st.rerun()

        pastas = st.session_state.get("pastas", [])
        if pastas:
            mapa = {p["caminho"]: p for p in pastas}
            escolhidas = st.multiselect(
                "Pastas do Outlook (pode escolher varias)",
                list(mapa.keys()),
                key="sel_pastas_outlook",
                help="Selecione uma ou mais pastas. Cada pasta sera varrida "
                "separadamente e os resultados serao somados.",
            )

            if escolhidas:
                total_itens = sum(
                    mapa[c].get("total_itens", 0)
                    for c in escolhidas
                    if mapa[c].get("total_itens", -1) > 0
                )
                st.caption(
                    f"{len(escolhidas)} pasta(s) selecionada(s) | "
                    f"~{total_itens} itens no total"
                )

            col1, col2 = st.columns(2)
            dias = col1.number_input("Dias para tras (0 = todos)", min_value=0, value=7)
            recursivo = col2.checkbox("Incluir subpastas", value=False)

            if st.button(
                "Coletar agora",
                type="primary",
                key="btn_coletar",
                disabled=not escolhidas,
            ):
                progresso = st.progress(0.0, text="Iniciando coleta...")
                acumulado = {
                    "remessas": {},
                    "total_emails": 0,
                    "pastas": {},
                    "erros": [],
                }

                for i, caminho in enumerate(escolhidas, start=1):
                    progresso.progress(
                        (i - 1) / len(escolhidas),
                        text=f"[{i}/{len(escolhidas)}] {caminho}",
                    )
                    try:
                        r = coletar_todos(
                            caminho_pasta=caminho,
                            pasta_destino=PASTA_ANEXOS_PADRAO,
                            dias=int(dias) or None,
                            recursivo=recursivo,
                        )
                    except Exception as e:
                        acumulado["erros"].append(f"{caminho}: {e}")
                        continue

                    if not r.get("ok"):
                        acumulado["erros"].append(f"{caminho}: {r.get('erro')}")
                        continue

                    acumulado["total_emails"] += r.get("total_emails", 0)
                    for rem, dados in r.get("remessas", {}).items():
                        if rem not in acumulado["remessas"]:
                            acumulado["remessas"][rem] = {"anexos": []}
                        acumulado["remessas"][rem]["anexos"].extend(
                            dados.get("anexos", [])
                        )
                    acumulado["pastas"][caminho] = {
                        "emails": r.get("total_emails", 0),
                        "remessas": len(r.get("remessas", {})),
                    }

                progresso.progress(1.0, text="Coleta concluida.")

                for erro in acumulado["erros"]:
                    st.error(f"Falha na coleta: {erro}")

                if acumulado["pastas"]:
                    st.success(
                        f"Coleta concluida: {acumulado['total_emails']} "
                        f"e-mails, {len(acumulado['remessas'])} remessas "
                        f"em {len(acumulado['pastas'])} pasta(s)."
                    )
                # Sinalizacao: itens do escopo x itens reconhecidos.
                # Compara o escopo inteiro (pasta + subpastas quando
                # marcado), para nao acusar falta onde o e-mail foi lido
                # na subpasta. Nao altera coleta, regex nem banco: so
                # informa. A porcentagem existe porque o numero absoluto
                # sozinho nao diz se e ruido normal ou falha grave.
                def _total_do_escopo(_pastas, _caminho, _recursivo):
                    _prefixo = _caminho.rstrip("/") + "/"
                    _soma = 0
                    for _p in _pastas:
                        _c = _p.get("caminho") or ""
                        if _c == _caminho or (
                            _recursivo and _c.startswith(_prefixo)
                        ):
                            _t = _p.get("total_itens") or 0
                            if _t > 0:
                                _soma += _t
                    return _soma

                _total_geral = 0
                _reconhecido_geral = 0
                _vazias = []
                _detalhe = {}
                for _caminho in escolhidas:
                    _no_escopo = _total_do_escopo(pastas, _caminho, recursivo)
                    if not _no_escopo:
                        continue
                    _info = acumulado["pastas"].get(_caminho) or {}
                    _lidos = _info.get("listados") or _info.get("emails") or 0
                    _total_geral += _no_escopo
                    _reconhecido_geral += _lidos
                    if not _lidos:
                        _vazias.append((_caminho, _no_escopo))
                    elif _no_escopo > _lidos:
                        _detalhe[_caminho] = (_no_escopo, _lidos)

                _fora = _total_geral - _reconhecido_geral

                if _fora > 0:
                    _pct = round(100 * _fora / _total_geral)
                    _texto = (
                        f"Ficaram {_fora} de {_total_geral} e-mails sem "
                        f"reconhecimento de remessa ({_pct}%). "
                        "Isso costuma ser assunto fora do padrao ou e-mail "
                        "mais antigo que a janela de dias."
                    )
                    if _pct >= 15:
                        st.warning(
                            _texto + " A porcentagem esta alta: confira a "
                            "lista abaixo antes de conciliar."
                        )
                    else:
                        st.info(_texto)
                    with st.expander("Ver pasta por pasta"):
                        for _c, (_total, _lido) in _detalhe.items():
                            st.write(
                                f"**{_c}** — {_total} na pasta · "
                                f"{_lido} reconhecido(s) · "
                                f"{_total - _lido} fora"
                            )

                if _vazias:
                    st.warning(
                        f"{len(_vazias)} pasta(s) tinham e-mails e nenhum "
                        "foi reconhecido. Quase sempre e a janela de dias: "
                        "aumente o valor ou use 0 para varrer tudo."
                    )
                    with st.expander("Ver pastas sem reconhecimento"):
                        for _c, _qtd in _vazias:
                            st.write(f"**{_c}** — {_qtd} e-mail(s) na pasta")

                with st.expander("Detalhes por pasta"):
                        st.json(acumulado["pastas"])
        else:
            st.info("Clique em 'Carregar pastas' para listar as pastas do Outlook.")

    except Exception as e:
        st.error(f"Falha na coleta: {e}")

# ================================================================
# ABA 2 — CONCILIAR
# ================================================================
with abas[1]:
    st.subheader("Conciliar anexos baixados")
    st.caption(f"Processa a pasta raiz: {PASTA_ANEXOS_PADRAO}")

    _raiz = Path(PASTA_ANEXOS_PADRAO)
    _controle = _raiz / ".ultimo_processamento"

    try:
        _dados = json.loads(_controle.read_text().strip())
        if not isinstance(_dados, dict):
            raise ValueError
    except (OSError, ValueError, json.JSONDecodeError):
        _dados = {}

    _ts = float(_dados.get("timestamp") or 0.0)

    col_info, col_reset = st.columns([3, 1])
    with col_info:
        if _ts > 0:
            _quando = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(_ts))
            st.info(f"**Ultimo processamento (modo arquivo novo):** {_quando}")
            c_a, c_b, c_c = st.columns(3)
            c_a.metric("Remessas", _dados.get("total", 0))
            c_b.metric("Processadas", _dados.get("processadas", 0))
            c_c.metric("Falhas", _dados.get("falhas", 0))
        else:
            st.warning(
                "**Nenhum processamento registrado ainda.** A primeira "
                "execucao no modo 'arquivo novo' vai processar todas as "
                "remessas com arquivo."
            )

    with col_reset:
        if st.button(
            "Resetar controle",
            key="btn_reset_controle",
            help="Apaga o registro do ultimo processamento. A proxima "
            "execucao no modo 'arquivo novo' vai reprocessar todas as "
            "remessas com arquivo.",
        ):
            try:
                _controle.unlink()
                st.success("Controle resetado.")
                st.rerun()
            except FileNotFoundError:
                st.info("O controle ja nao existia.")
            except OSError as e:
                st.error(f"Falha ao resetar: {e}")

    st.divider()

    modo = st.radio(
        "O que processar",
        [
            "Somente remessas com arquivo novo",
            "Todas as remessas",
            "Remessas especificas",
        ],
        horizontal=True,
        key="modo_conciliar",
    )

    remessas_escolhidas = None
    remessas_novas = []
    if modo == "Somente remessas com arquivo novo":
        desde = _ler_controle(_controle)
        remessas_novas, _detalhes_novas = _remessas_com_arquivo_novo(
            _raiz, desde
        )
        if not remessas_novas:
            st.info(
                "Nenhuma remessa com arquivo mais novo que o ultimo "
                "processamento. Use 'Todas as remessas' para reprocessar "
                "do zero, ou 'Resetar controle' para ignorar a data."
            )
        else:
            st.caption(
                f"{len(remessas_novas)} remessa(s) com arquivo mais novo "
                "que o ultimo processamento."
            )
            with st.expander(
                f"Ver as {len(remessas_novas)} remessas selecionadas"
            ):
                st.write(", ".join(remessas_novas))
    elif modo == "Remessas especificas":
        try:
            todas_remessas = sorted(
                x.name for x in _raiz.iterdir() if x.is_dir()
            )
        except Exception:
            todas_remessas = []
        remessas_escolhidas = st.multiselect(
            "Remessas", todas_remessas, key="sel_conciliar"
        )

    _sem_alvo = (
        modo == "Somente remessas com arquivo novo" and not remessas_novas
    ) or (modo == "Remessas especificas" and not remessas_escolhidas)

    if st.button(
        "Conciliar",
        type="primary",
        key="btn_conciliar",
        disabled=_sem_alvo,
    ):
        try:
            from pipeline import processar_pasta_raiz

            if modo == "Somente remessas com arquivo novo":
                alvo = remessas_novas
            elif modo == "Remessas especificas":
                alvo = remessas_escolhidas
            else:
                alvo = None

            with st.spinner("Conciliando..."):
                retorno = processar_pasta_raiz(
                    PASTA_ANEXOS_PADRAO,
                    remessas=alvo or None,
                    apenas_novas=False,
                )

            if retorno.get("ok") and modo in (
                "Somente remessas com arquivo novo",
                "Todas as remessas",
            ):
                _gravar_controle(
                    _controle,
                    {
                        "timestamp": time.time(),
                        "total": retorno.get("total", 0),
                        "processadas": retorno.get("completas", 0)
                        + retorno.get("incompletas", 0),
                        "falhas": retorno.get("erros", 0),
                        "modo": modo,
                    },
                )

            if not retorno.get("ok"):
                st.error(retorno.get("motivo") or "Falha na conciliacao.")
            else:
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Selecionadas", retorno.get("total", 0))
                c2.metric("Completas", retorno.get("completas", 0))
                c3.metric("Incompletas", retorno.get("incompletas", 0))
                c4.metric("Puladas", retorno.get("puladas", 0))
                st.caption(f"Erros: {retorno.get('erros', 0)}")

                if retorno.get("total", 0) == 0:
                    st.warning(
                        "Nenhuma remessa selecionada. Se voce esperava "
                        "processar algo, mude o modo para 'Todas as remessas' "
                        "ou clique em 'Resetar controle'."
                    )

                resultados = retorno.get("resultados") or []
                if resultados:
                    def _tem_tipo(resultado, tipo):
                        return any(
                            d.get("tipo") == tipo
                            for d in (resultado.get("documentos") or [])
                        )

                    tabela = [
                        {
                            "Remessa": r.get("remessa"),
                            "Status": r.get("status") or r.get("motivo") or "-",
                            "Completa": "Sim" if r.get("completa") else "Nao",
                            "Guia": "OK" if _tem_tipo(r, 'GUIA_FISCAL') else "-",
                            "Jadlog": "OK" if _tem_tipo(r, 'COMPROVANTE_JADLOG') else "-",
                            "Cliente": "OK" if _tem_tipo(r, 'COMPROVANTE_REEMBOLSO') else "-",
                        }
                        for r in resultados
                    ]
                    st.dataframe(tabela, width="stretch", hide_index=True)

                if retorno.get("puladas"):
                    st.caption(
                        f"{retorno['puladas']} remessa(s) pulada(s) por ja "
                        "existirem no banco."
                    )
        except Exception as e:
            st.error(f"Falha na conciliacao: {e}")

# ================================================================
# ABA 3 — PAINEL (dashboard + estatisticas + exportar)
# ================================================================
with abas[2]:
    st.subheader("Painel de acompanhamento")

    # Nomes de situacao em portugues. O banco guarda o codigo interno,
    # a tela mostra o que a pessoa usa no dia a dia.
    NOMES_STATUS = {
        "AGUARDANDO_REEMBOLSO": "Aguardando reembolso do cliente",
        "INCOMPLETA": "Faltando documento",
        "CONFERIDO": "Conferido",
        "REVISAO_MANUAL": "Revisao manual",
        "DIVERGENCIA_VALOR": "Divergencia de valor",
        "DIVERGENCIA_NF": "Divergencia de nota fiscal",
        "DIVERGENCIA_DATA": "Divergencia de data",
        "DIVERGENCIA_CNPJ": "Divergencia de CNPJ",
        "AGRUPADO": "Varios reembolsos no mesmo comprovante",
        "AGRUPADO_CONF": "Agrupado e conferido",
        "PARCIAL": "Pago parcial",
    }

    TITULOS_TABELA = {
        "reembolsos": "Remessas",
        "email_processado": "E-mails ja lidos",
        "historico_conciliacao": "Historico de conciliacoes",
        "fila_treinamento": "Itens de treinamento de layout",
        "layout_treinado": "Layouts ensinados",
    }

    # Tabelas de controle do proprio banco. Nao dizem nada sobre o
    # trabalho e so ocupavam espaco na tela.
    TABELAS_IGNORADAS = {"sqlite_sequence", "schema_version"}

    def _nome_status(codigo) -> str:
        if not codigo:
            return "Sem situacao"
        return NOMES_STATUS.get(codigo, str(codigo).replace("_", " "))

    try:
        if "reembolsos" not in tabelas_existentes():
            st.warning("Tabela reembolsos nao encontrada no banco.")
        else:
            por_status = consultar(
                "SELECT status, COUNT(*) AS qtd FROM reembolsos "
                "GROUP BY status ORDER BY COUNT(*) DESC"
            )
            _itens = [(r["status"], r["qtd"]) for r in por_status]
            for _ini in range(0, len(_itens), 4):
                _bloco = _itens[_ini:_ini + 4]
                _cols = st.columns(len(_bloco))
                for _col, (_cod, _qtd) in zip(_cols, _bloco):
                    _col.metric(_nome_status(_cod), _qtd)
            st.caption(f"Total: {sum(r['qtd'] for r in por_status)} remessas")

            st.divider()
            st.write("**Ultimas atualizacoes**")
            _ultimas = consultar(
                "SELECT numero_remessa, numero_nf, status, score, "
                "valor_guia, valor_reembolso_cliente, data_atualizacao "
                "FROM reembolsos ORDER BY data_atualizacao DESC LIMIT 50"
            )
            st.dataframe(
                [
                    {
                        "Remessa": r["numero_remessa"],
                        "Nota fiscal": r["numero_nf"],
                        "Situacao": _nome_status(r["status"]),
                        "Confianca": r["score"],
                        "Valor da guia": r["valor_guia"],
                        "Valor reembolsado": r["valor_reembolso_cliente"],
                        "Atualizada em": r["data_atualizacao"],
                    }
                    for r in _ultimas
                ],
                width="stretch",
                hide_index=True,
            )
    except Exception as e:
        st.warning(f"Nao foi possivel carregar o painel: {e}")

    st.divider()
    st.write("**Resumo do banco**")
    try:
        for _nome in tabelas_existentes():
            if _nome in TABELAS_IGNORADAS:
                continue
            _qtd = consultar(f'SELECT COUNT(*) AS n FROM "{_nome}"')[0]["n"]
            _titulo = TITULOS_TABELA.get(_nome, _nome)
            st.write(f"**{_titulo}**: {_qtd} registro(s)")
    except Exception as e:
        st.warning(f"Nao foi possivel ler o resumo do banco: {e}")

    st.divider()
    st.write("**Exportar para Excel**")
    st.caption(
        "Gera a planilha com as remessas do banco e libera o download. "
        "O arquivo tambem fica salvo na pasta de exportacao."
    )
    if st.button("Gerar planilha", type="primary", key="btn_exportar"):
        try:
            from export_excel import exportar
            with st.spinner("Gerando planilha..."):
                _caminho = Path(exportar())
            if _caminho.is_file():
                st.session_state["planilha_bytes"] = _caminho.read_bytes()
                st.session_state["planilha_nome"] = _caminho.name
                st.success(f"Planilha gerada: {_caminho.name}")
            else:
                st.error(
                    "A planilha foi gerada mas o arquivo nao apareceu em "
                    f"{_caminho}. Confira a pasta de exportacao."
                )
        except Exception as e:
            st.error(f"Falha na exportacao: {e}")

    if st.session_state.get("planilha_bytes"):
        st.download_button(
            "Baixar planilha",
            data=st.session_state["planilha_bytes"],
            file_name=(
                st.session_state.get("planilha_nome") or "reembolsos.xlsx"
            ),
            mime=(
                "application/vnd.openxmlformats-officedocument"
                ".spreadsheetml.sheet"
            ),
            key="btn_baixar_planilha",
        )
        try:
            from config import PASTA_EXPORTACAO
            st.caption(f"A copia local fica em: {PASTA_EXPORTACAO}")
        except Exception:
            pass

with abas[3]:
    st.caption(
        "Revisao de remessas e a tela de trabalho. "
        "Historico de treinamento e so consulta."
    )

    sub_revisao, sub_treino = st.tabs(
        ["Revisao de remessas", "Historico de treinamento"]
    )

    # ------------------------------------------------------------
    # SUB-ABA 1 — REVISAO DE REMESSAS
    # ------------------------------------------------------------
    with sub_revisao:
        import tela_revisar

        tela_revisar.main()

        with st.expander("Acoes rapidas por remessa"):
            st.caption(
                "Aprovar como conferido ou marcar para revisao manual. "
                "Use depois de conferir os documentos acima."
            )
            try:
                remessas_revisao = consultar(
                    "SELECT numero_remessa, status, score FROM reembolsos "
                    "WHERE status IN ('INCOMPLETA', 'REVISAO_MANUAL', "
                    "'DIVERGENCIA_VALOR', 'DIVERGENCIA_NF', "
                    "'DIVERGENCIA_DATA', 'AGUARDANDO_REEMBOLSO', "
                    "'DIVERGENCIA_CNPJ') "
                    "ORDER BY data_atualizacao DESC"
                )
            except Exception as e:
                remessas_revisao = []
                st.warning(f"Falha ao listar remessas: {e}")

            if remessas_revisao:
                mapa = {
                    f"{r['numero_remessa']} — {r['status']} "
                    f"(score {r['score']})": r["numero_remessa"]
                    for r in remessas_revisao
                }
                escolha = st.selectbox(
                    "Remessa", list(mapa.keys()), key="acao_remessa"
                )
                remessa_alvo = mapa[escolha]

                b1, b2 = st.columns(2)
                if b1.button(
                    "Aprovar como conferido",
                    type="primary",
                    key="btn_aprovar",
                ):
                    executar(
                        "UPDATE reembolsos SET status = 'CONFERIDO', "
                        "motivo_incompleta = NULL, "
                        "data_atualizacao = datetime('now') "
                        "WHERE numero_remessa = ?",
                        (remessa_alvo,),
                    )
                    st.success(f"{remessa_alvo} aprovada como CONFERIDO.")
                    st.rerun()

                if b2.button("Marcar para revisao manual", key="btn_revisao"):
                    executar(
                        "UPDATE reembolsos SET status = 'REVISAO_MANUAL', "
                        "data_atualizacao = datetime('now') "
                        "WHERE numero_remessa = ?",
                        (remessa_alvo,),
                    )
                    st.info(f"{remessa_alvo} marcada para revisao manual.")
                    st.rerun()
            else:
                st.info("Nenhuma remessa em fila para acao rapida.")

    # ------------------------------------------------------------
    # SUB-ABA 2 — HISTORICO DE TREINAMENTO DE LAYOUT
    # ------------------------------------------------------------
    with sub_treino:
        st.subheader("Historico de treinamento de layout")
        st.caption(
            "Documentos cujo layout foi ensinado ao sistema. "
            "Isto nao e a fila de revisao de remessas."
        )

        incluir_resolvidos = st.checkbox(
            "Mostrar tambem os ja resolvidos",
            value=True,
            key="treino_incluir_resolvidos",
        )

        try:
            pendentes = _listar_fila_treinamento(
                incluir_resolvidos=incluir_resolvidos
            )
        except Exception as e:
            st.error(f"Falha ao ler a fila de treinamento: {e}")
            pendentes = []

        if not pendentes:
            st.info(
                "Nenhum registro de treinamento. "
                "Nenhum documento precisou de ajuste de layout."
            )
        else:
            total = len(pendentes)
            por_sev = {
                s: sum(1 for item in pendentes if item["_severidade"] == s)
                for s in range(4)
            }
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Registros", total)
            c2.metric("Criticos", por_sev[0])
            c3.metric("Alto", por_sev[1])
            c4.metric("Medio", por_sev[2])
            c5.metric("Baixo", por_sev[3])

            st.divider()
            sev_filtro, tipos_filtro, remessas_filtro = _render_filtros(
                pendentes, "treino"
            )
            filtrados = _filtrar_itens(
                pendentes, sev_filtro, tipos_filtro, remessas_filtro
            )
            st.caption(f"Mostrando {len(filtrados)} de {total} registros")

            if not filtrados:
                st.info("Nenhum registro corresponde aos filtros.")
            else:
                opcoes = {}
                for item in filtrados:
                    campos_item = _campos_do_json(item.get("campos_json"))
                    marca = (
                        " (editado)"
                        if campos_item.get("editado_manualmente")
                        else ""
                    )
                    label = (
                        f"{item['_severidade_label']} #{item['id']} — "
                        f"{Path(item['caminho_arquivo']).name} "
                        f"({item['tipo_documento']}, conf {item['confianca']})"
                        f"{marca}"
                    )
                    opcoes[label] = item

                escolha = st.selectbox(
                    "Registro", list(opcoes.keys()), key="sel_treino"
                )
                item = opcoes[escolha]
                campos_atuais = _campos_do_json(item.get("campos_json"))

                col_doc, col_form = st.columns([1, 1])
                with col_doc:
                    st.write("**Documento**")
                    mostrar_documento(item["caminho_arquivo"], altura=460)

                with col_form:
                    st.write("**Edicao**")
                    tipo_atual = item["tipo_documento"]
                    idx_tipo = (
                        TIPOS_DOC.index(tipo_atual)
                        if tipo_atual in TIPOS_DOC
                        else 0
                    )
                    novo_tipo = st.selectbox(
                        "Tipo do documento",
                        TIPOS_DOC,
                        index=idx_tipo,
                        key=f"tipo_{item['id']}",
                    )

                    remessas = _listar_remessas()
                    rem_atual = item["numero_remessa"]
                    idx_rem = (
                        remessas.index(rem_atual)
                        if rem_atual in remessas
                        else 0
                    )
                    nova_remessa = st.selectbox(
                        "Remessa vinculada",
                        remessas or [rem_atual],
                        index=idx_rem if remessas else 0,
                        key=f"rem_{item['id']}",
                    )

                    st.divider()
                    st.write("**Campos extraidos**")

                    def _campo(chave, rotulo, numerico=False):
                        valor = campos_atuais.get(chave)
                        vazio = valor in (None, "", 0, 0.0)
                        label = f"{'!' if vazio else 'ok'} {rotulo}"
                        if numerico:
                            return st.number_input(
                                label,
                                value=(float(valor) if not vazio else 0.0),
                                step=0.01,
                                format="%.2f",
                                key=f"{chave}_{item['id']}",
                            )
                        return st.text_input(
                            label,
                            value=str(valor) if not vazio else "",
                            key=f"{chave}_{item['id']}",
                        )

                    editados = {}
                    for chave, _sev, _cat in CAMPOS_POR_TIPO.get(
                        novo_tipo, []
                    ):
                        editados[chave] = _campo(
                            chave,
                            ROTULOS_CAMPOS.get(chave, chave),
                            numerico=chave in CAMPOS_NUMERICOS,
                        )

                    st.divider()
                    nova_confianca = st.slider(
                        "Confianca",
                        min_value=0,
                        max_value=100,
                        value=int(item["confianca"] or 0),
                        key=f"conf_{item['id']}",
                    )
                    marcar_resolvido = st.checkbox(
                        "Marcar como resolvido",
                        value=True,
                        key=f"resolv_{item['id']}",
                    )

                    if st.button("Salvar", type="primary", key="btn_treino"):
                        novos_campos = dict(campos_atuais)
                        for k, v in editados.items():
                            if v not in (None, ""):
                                novos_campos[k] = v
                        novos_campos["editado_manualmente"] = True
                        novo_json = _ler_json_bruto(item.get("campos_json"))
                        novo_json["campos"] = novos_campos
                        novo_json["confianca"] = nova_confianca
                        novo_json["editado_manualmente"] = True
                        executar(
                            "UPDATE fila_treinamento "
                            "SET campos_json = ?, confianca = ?, "
                            "tipo_documento = ?, numero_remessa = ?, "
                            "resolvido = ? WHERE id = ?",
                            (
                                json.dumps(novo_json, ensure_ascii=False),
                                nova_confianca,
                                novo_tipo,
                                nova_remessa,
                                1 if marcar_resolvido else 0,
                                item["id"],
                            ),
                        )
                        st.success(f"Registro #{item['id']} atualizado.")
                        st.rerun()

with abas[4]:
    st.subheader("Reprocessar")
    st.caption(
        "Roda o pipeline de novo. Escolha o que reprocessar: remessas "
        "inteiras ou itens da fila de treinamento."
    )

    alvo = st.radio(
        "O que reprocessar",
        ["Remessas", "Fila de treinamento"],
        horizontal=True,
        key="alvo_reproc",
    )

    # ------------------------------------------------------------
    # REMESSAS
    # ------------------------------------------------------------
    if alvo == "Remessas":
        st.divider()
        try:
            remessas = _listar_remessas()
            selecionadas = st.multiselect("Remessas", remessas, key="sel_reproc")

            if st.button(
                "Reprocessar remessas",
                type="primary",
                disabled=not selecionadas,
                key="btn_reproc_remessas",
            ):
                from reprocessar import reprocessar_lote

                with st.spinner("Processando..."):
                    retorno = reprocessar_lote(selecionadas)

                st.success(
                    f"Processadas: {retorno.get('processadas', 0)} | "
                    f"Falhas: {retorno.get('falhas', 0)}"
                )
                for r in retorno.get("resultados", []):
                    tipos = [
                        d.get("tipo")
                        for d in (r.get("documentos") or [])
                    ]
                    with st.expander(f"{r['remessa']} — {r['status']}"):
                        st.write(f"**Score:** {r.get('score')}")
                        st.write(
                            "**Guia:** "
                            + ("OK" if "GUIA_FISCAL" in tipos else "-")
                        )
                        st.write(
                            "**Comp. Jadlog:** "
                            + ("OK" if "COMPROVANTE_JADLOG" in tipos else "-")
                        )
                        st.write(
                            "**Comp. cliente:** "
                            + (
                                "OK"
                                if "COMPROVANTE_REEMBOLSO" in tipos
                                else "-"
                            )
                        )
                        if not tipos:
                            st.caption(
                                "Documentos nao retornados pelo reprocessamento."
                            )
        except Exception as e:
            st.warning(f"Nao foi possivel reprocessar: {e}")

    # ------------------------------------------------------------
    # FILA DE TREINAMENTO
    # ------------------------------------------------------------
    else:
        st.divider()
        st.caption(
            "Roda o OCR e a extracao de novo em todos os itens pendentes. "
            "Use o dry-run para ver o resultado antes de gravar."
        )
        try:
            pendentes_total = consultar(
                "SELECT COUNT(*) AS n FROM fila_treinamento WHERE resolvido = 0"
            )[0]["n"]
        except Exception:
            pendentes_total = 0

        st.metric("Itens pendentes na fila", pendentes_total)

        if pendentes_total == 0:
            st.success("Fila vazia. Nada a reprocessar.")
        else:
            col_lim, col_dry = st.columns(2)
            limite_lote = col_lim.number_input(
                "Limite de itens (0 = todos)",
                min_value=0,
                value=0,
                step=5,
                key="fila_limite",
            )
            dry_run = col_dry.checkbox(
                "Dry-run (nao grava)", value=True, key="fila_dry"
            )

            if st.button("Reprocessar fila", type="primary", key="fila_btn"):
                try:
                    from reprocessar_fila import reprocessar

                    with st.spinner("Reprocessando a fila..."):
                        ret = reprocessar(
                            limite=int(limite_lote) or None,
                            aplicar=not dry_run,
                        )

                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Processados", ret["total"])
                    c2.metric("Resolvidos", ret["resolvidos"])
                    c3.metric("Falhando", ret["falhando"])
                    c4.metric("Erros", ret["erros"])

                    if ret["aplicado"]:
                        st.success("Campos gravados no banco.")
                    else:
                        st.info("Dry-run: nada foi gravado.")

                    detalhes = ret.get("detalhes") or []
                    if detalhes:
                        st.divider()
                        st.write("**Antes e depois por item**")
                        tabela = []
                        for d in detalhes:
                            antes = d.get("antes") or {}
                            depois = d.get("depois") or {}
                            valor_antes = (
                                antes.get("valor_reembolso")
                                or antes.get("valor_pago_jadlog")
                                or antes.get("valor_guia")
                            )
                            valor_depois = (
                                depois.get("valor_reembolso")
                                or depois.get("valor_pago_jadlog")
                                or depois.get("valor_guia")
                            )
                            tabela.append(
                                {
                                    "Status": d.get("status"),
                                    "ID": d.get("id"),
                                    "Arquivo": d.get("arquivo"),
                                    "Tipo": d.get("tipo"),
                                    "Valor antes": valor_antes,
                                    "Valor depois": valor_depois,
                                    "Faltando": ", ".join(d.get("faltando") or [])
                                    or "-",
                                    "Conf.": d.get("confianca"),
                                }
                            )
                        st.dataframe(tabela, width="stretch", hide_index=True)

                        falhando = [
                            d for d in detalhes if d.get("status") == "FALHANDO"
                        ]
                        if falhando:
                            st.warning(
                                f"{len(falhando)} item(ns) continuam sem todos "
                                "os campos. Veja a coluna 'Faltando' acima."
                            )
                except Exception as e:
                    st.error(f"Falha no reprocessamento: {e}")

# ================================================================
# ABA 6 — SISTEMA (layouts treinados + backup)
# ================================================================
with abas[5]:
    st.subheader("Sistema")

    st.write("**Layouts treinados**")
    try:
        if "layout_treinado" in tabelas_existentes():
            layouts = consultar("SELECT * FROM layout_treinado ORDER BY id DESC")
            st.metric("Layouts registrados", len(layouts))
            if layouts:
                st.dataframe(layouts, width="stretch", hide_index=True)
            else:
                st.info("Nenhum layout registrado ainda.")
        else:
            st.info("Tabela de layouts nao encontrada no banco.")
    except Exception as e:
        st.warning(f"Nao foi possivel ler os layouts: {e}")

    st.divider()
    st.write("**Backup do banco**")
    motivo = st.text_input("Motivo", "manual", key="backup_motivo")

    if st.button("Fazer backup", type="primary", key="btn_backup"):
        try:
            from backup import criar_backup

            with st.spinner("Copiando..."):
                retorno = criar_backup(motivo=motivo)
            st.success(f"Backup criado: {retorno}")
        except Exception as e:
            st.error(f"Falha no backup: {e}")

    st.divider()
    st.write("**Backups existentes**")
    try:
        from backup import listar_backups

        backups = listar_backups()
        if backups:
            st.dataframe(backups, width="stretch", hide_index=True)
        else:
            st.caption("Nenhum backup ainda.")
    except Exception as e:
        st.warning(f"Nao foi possivel listar os backups: {e}")
