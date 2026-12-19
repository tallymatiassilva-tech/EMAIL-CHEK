"""Aba REVISAR — tudo que precisa de atenção, num só lugar.

O QUE ENTRA NESTA ABA
Não é só campo faltando. Entra tudo que impede a remessa de fechar:

  CAMPO        campo obrigatório não lido ou lido com baixa confiança
  DIVERGENCIA  valores, datas ou CNPJs que não batem entre os documentos
  DOCUMENTO    documento ausente ou ilegível
  CONCILIACAO  remessa em REVISAO_MANUAL ou divergência de conciliação

O usuário filtra pelo que quer ajustar e resolve item por item.

ESTRUTURA
1. Filtros no topo: tipo de pendência, cliente, formato da guia, busca
2. Tabela de pendências, uma linha por problema (não por remessa)
3. Ao abrir uma remessa, o detalhe mostra os campos e o texto do PDF

O QUE MUDOU NESTA VERSÃO
As constantes de pendência agora vêm do config, não do pipeline. Antes
esta tela importava do pipeline, e o pipeline importava do config — o
que criava dependência circular quando o pipeline precisava da tela.
Agora os dois importam do config, e a tela só usa o pipeline para as
funções de processamento.

COMO RODAR
  streamlit run tela_revisar.py

Depende de:
  pipeline.listar_pendencias()
  pipeline.detalhar_remessa()
  pipeline.aplicar_correcoes()
  pipeline.reprocessar()
"""

import streamlit as st

import database as db
import pipeline
from config import (
    CAMPO_BAIXA,
    CAMPO_NAO_LIDO,
    CAMPO_OK,
    NOMES_CAMPOS,
    PEND_CAMPO,
    PEND_CONCILIACAO,
    PEND_DIVERGENCIA,
    PEND_DOCUMENTO,
)

# ---------------------------------------------------------------------------
# CONFIGURAÇÃO
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Revisar",
    page_icon="🔎",
    layout="wide",
)

CORES_ESTADO = {
    CAMPO_OK: "#1a7f37",
    CAMPO_BAIXA: "#bf8700",
    CAMPO_NAO_LIDO: "#cf222e",
}

TEXTO_ESTADO = {
    CAMPO_OK: "ok",
    CAMPO_BAIXA: "baixa confiança",
    CAMPO_NAO_LIDO: "não lido",
}

# Tipos de pendência que a aba mostra, na ordem em que aparecem.
TIPOS_PENDENCIA = {
    PEND_CAMPO: "Campo faltando ou duvidoso",
    PEND_DIVERGENCIA: "Divergência entre documentos",
    PEND_DOCUMENTO: "Documento ausente ou ilegível",
    PEND_CONCILIACAO: "Conciliação pendente",
}

CORES_TIPO = {
    PEND_CAMPO: "#cf222e",
    PEND_DIVERGENCIA: "#bf8700",
    PEND_DOCUMENTO: "#8250df",
    PEND_CONCILIACAO: "#0969da",
}


# ---------------------------------------------------------------------------
# INICIALIZAÇÃO
# ---------------------------------------------------------------------------


@st.cache_resource
def _iniciar_banco():
    """Garante que o banco existe e está migrado antes da primeira consulta."""
    db.init_db()
    return True


_iniciar_banco()


def _estado_sessao():
    """Cria as chaves de sessão que a tela usa."""
    if "remessa_aberta" not in st.session_state:
        st.session_state.remessa_aberta = None
    if "mensagem" not in st.session_state:
        st.session_state.mensagem = None


_estado_sessao()


# ---------------------------------------------------------------------------
# COMPONENTES VISUAIS
# ---------------------------------------------------------------------------


def _badge(texto: str, cor: str) -> str:
    """Devolve o HTML de um selo colorido."""
    return (
        f'<span style="background:{cor};color:#fff;padding:2px 8px;'
        f'border-radius:10px;font-size:12px;font-weight:600;">{texto}</span>'
    )


def _badge_estado(estado: str) -> str:
    return _badge(TEXTO_ESTADO.get(estado, estado), CORES_ESTADO.get(estado, "#6e7781"))


def _badge_tipo(tipo: str) -> str:
    return _badge(TIPOS_PENDENCIA.get(tipo, tipo), CORES_TIPO.get(tipo, "#6e7781"))


def _mostrar_mensagem():
    """Exibe a mensagem da última ação, se houver."""
    if not st.session_state.mensagem:
        return
    tipo, texto = st.session_state.mensagem
    if tipo == "success":
        st.success(texto)
    elif tipo == "warning":
        st.warning(texto)
    else:
        st.error(texto)
    st.session_state.mensagem = None


def _formatar_reais(valor) -> str:
    """Formata um número em reais. Devolve travessão quando vazio."""
    if not valor:
        return "—"
    try:
        return (
            f"R$ {float(valor):,.2f}".replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )
    except (TypeError, ValueError):
        return str(valor)


# ---------------------------------------------------------------------------
# FILTROS
# ---------------------------------------------------------------------------


def _barra_filtros(pendencias: list[dict]) -> list[dict]:
    """Filtros no topo. Devolve as pendências que passaram no filtro."""
    st.subheader("Filtros")

    col1, col2, col3, col4 = st.columns([2, 2, 2, 2])

    with col1:
        tipos_disponiveis = sorted({p["tipo_pendencia"] for p in pendencias})
        tipos_escolhidos = st.multiselect(
            "Tipo de pendência",
            options=tipos_disponiveis,
            default=tipos_disponiveis,
            format_func=lambda t: TIPOS_PENDENCIA.get(t, t),
        )

    with col2:
        clientes = sorted({p.get("cliente") or "—" for p in pendencias})
        clientes_escolhidos = st.multiselect(
            "Cliente",
            options=clientes,
            default=[],
        )

    with col3:
        formatos = sorted({p.get("formato_guia") or "—" for p in pendencias})
        formatos_escolhidos = st.multiselect(
            "Formato da guia",
            options=formatos,
            default=[],
        )

    with col4:
        busca = st.text_input("Buscar remessa", placeholder="número ou parte dele")

    filtradas = []
    for p in pendencias:
        if p["tipo_pendencia"] not in tipos_escolhidos:
            continue
        if clientes_escolhidos and (p.get("cliente") or "—") not in clientes_escolhidos:
            continue
        if (
            formatos_escolhidos
            and (p.get("formato_guia") or "—") not in formatos_escolhidos
        ):
            continue
        if busca and busca.strip() not in str(p.get("numero_remessa", "")):
            continue
        filtradas.append(p)

    st.caption(f"{len(filtradas)} pendência(s) de {len(pendencias)} no total.")
    return filtradas


# ---------------------------------------------------------------------------
# LISTA DE PENDÊNCIAS
# ---------------------------------------------------------------------------


def _lista_pendencias(pendencias: list[dict]):
    """Uma linha por pendência, não por remessa."""
    st.subheader("Pendências")

    if not pendencias:
        st.info("Nenhuma pendência com os filtros atuais.")
        return

    # Agrupa por remessa para não repetir o cabeçalho
    por_remessa = {}
    for p in pendencias:
        por_remessa.setdefault(p["numero_remessa"], []).append(p)

    for remessa, itens in por_remessa.items():
        primeiro = itens[0]

        col1, col2, col3, col4 = st.columns([2, 3, 2, 1])

        with col1:
            st.markdown(f"**{remessa}**")
            st.caption(primeiro.get("cliente") or "—")

        with col2:
            for item in itens:
                st.markdown(
                    f"{_badge_tipo(item['tipo_pendencia'])} {item['descricao']}",
                    unsafe_allow_html=True,
                )

        with col3:
            st.markdown(_formatar_reais(primeiro.get("valor_guia")))
            st.caption(f"Formato: {primeiro.get('formato_guia') or '—'}")

        with col4:
            if st.button("Abrir", key=f"abrir_{remessa}", use_container_width=True):
                st.session_state.remessa_aberta = remessa
                st.rerun()

        st.divider()


# ---------------------------------------------------------------------------
# DETALHE
# ---------------------------------------------------------------------------


def _converter(campo: str, texto: str):
    """Converte o texto digitado para o tipo certo do campo."""
    texto = texto.strip()

    if campo.startswith("valor"):
        limpo = texto.replace("R$", "").replace(" ", "")
        limpo = limpo.replace(".", "").replace(",", ".")
        try:
            return round(float(limpo), 2)
        except ValueError:
            return texto

    if campo == "cnpj":
        return "".join(c for c in texto if c.isdigit())

    return texto


def _painel_campos(detalhe: dict) -> dict:
    """Coluna esquerda: campos com estado e edição.

    Devolve o dicionário de correções digitadas pelo usuário.
    """
    st.subheader("Campos")

    campos = detalhe.get("campos", {})
    estados_por_arquivo = {}
    for doc in detalhe.get("documentos", []):
        estados_por_arquivo.update(doc.get("estados", {}))

    correcoes = {}

    for campo, valor in campos.items():
        nome = NOMES_CAMPOS.get(campo, campo)
        estado = estados_por_arquivo.get(campo, CAMPO_NAO_LIDO)

        col_nome, col_valor, col_estado = st.columns([2.5, 3, 1.5])

        with col_nome:
            st.markdown(f"**{nome}**")

        with col_valor:
            if estado == CAMPO_OK:
                st.text(valor if valor not in (None, "") else "—")
            else:
                novo = st.text_input(
                    nome,
                    value="" if valor is None else str(valor),
                    key=f"campo_{campo}",
                    label_visibility="collapsed",
                    placeholder="digite o valor correto",
                )
                if novo and novo != str(valor or ""):
                    correcoes[campo] = _converter(campo, novo)

        with col_estado:
            st.markdown(_badge_estado(estado), unsafe_allow_html=True)

    return correcoes


def _painel_divergencias(detalhe: dict):
    """Mostra as divergências entre os documentos, se houver."""
    divergencias = detalhe.get("divergencias") or []
    if not divergencias:
        return

    st.subheader("Divergências")
    for d in divergencias:
        st.warning(d)


def _painel_texto(detalhe: dict):
    """Coluna direita: texto bruto de cada documento."""
    st.subheader("Texto do PDF")

    documentos = detalhe.get("documentos", [])
    if not documentos:
        st.info("Nenhum documento vinculado a esta remessa.")
        return

    abas = st.tabs([d.get("arquivo", "documento") for d in documentos])

    for aba, doc in zip(abas, documentos):
        with aba:
            if not doc.get("existe"):
                st.warning("Arquivo não encontrado no disco.")
                continue
            if doc.get("erro"):
                st.error(f"Falha ao ler: {doc['erro']}")
                continue
            st.caption(f"Tipo: {doc.get('tipo', '—')}")
            st.code(doc.get("texto") or "(texto vazio)", language=None)


def _rodape(detalhe: dict, correcoes: dict):
    """Botões de ação: reprocessar e salvar correção."""
    remessa = detalhe.get("remessa")

    col1, col2, col3 = st.columns([1, 1, 3])

    with col1:
        if st.button("Reprocessar", use_container_width=True):
            with st.spinner("Relendo os documentos..."):
                resultado = pipeline.reprocessar(remessa)
            if resultado.get("ok"):
                st.session_state.mensagem = (
                    "success",
                    f"Reprocessado. Status: {resultado.get('status')}",
                )
            else:
                st.session_state.mensagem = (
                    "error",
                    f"Falha: {resultado.get('motivo')}",
                )
            st.rerun()

    with col2:
        if st.button(
            "Salvar correção",
            type="primary",
            use_container_width=True,
            disabled=not correcoes,
        ):
            resultado = pipeline.aplicar_correcoes(remessa, correcoes)
            if resultado.get("ok"):
                faltando = resultado.get("faltando") or []
                if faltando:
                    st.session_state.mensagem = (
                        "warning",
                        f"Salvo. Ainda falta: {', '.join(faltando)}",
                    )
                else:
                    st.session_state.mensagem = (
                        "success",
                        "Salvo. Remessa completa.",
                    )
            else:
                st.session_state.mensagem = (
                    "error",
                    f"Falha: {resultado.get('motivo')}",
                )
            st.rerun()

    with col3:
        if correcoes:
            st.caption(f"{len(correcoes)} campo(s) alterado(s) aguardando gravação.")
        else:
            st.caption("Edite um campo para habilitar a gravação.")


def _tela_detalhe(remessa: str):
    """Detalhe de uma remessa."""
    if st.button("← Voltar para a lista"):
        st.session_state.remessa_aberta = None
        st.rerun()

    detalhe = pipeline.detalhar_remessa(remessa)
    if not detalhe.get("ok"):
        st.error(detalhe.get("motivo", "Remessa não encontrada"))
        return

    st.title(f"Remessa {remessa}")

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        st.metric("Status", detalhe.get("status", "—"))
    with col_b:
        st.metric("Formato da guia", detalhe.get("formato_guia") or "—")
    with col_c:
        st.metric("Cliente", detalhe.get("cliente") or "—")

    motivo = detalhe.get("motivo_incompleta")
    if motivo:
        st.warning(f"O que falta: {motivo}")

    _painel_divergencias(detalhe)

    st.divider()

    col_esq, col_dir = st.columns([1, 1], gap="large")

    with col_esq:
        correcoes = _painel_campos(detalhe)

    with col_dir:
        st.markdown("**Documentos originais**")
        _zoom = st.slider(
            "Zoom", 0.8, 2.5, 1.0, 0.1,
            key="zoom_doc_%s" % remessa,
            help="Aumenta a resolucao da renderizacao. O documento ocupa a "
                 "largura da coluna; use Baixar para abrir em tamanho real.",
        )
        try:
            from visualizador import mostrar_documentos

            mostrar_documentos(remessa, colunas=1, zoom=_zoom)
        except Exception as _e:
            st.error("Visualizador indisponivel: %s" % _e)
            import traceback

            st.code(traceback.format_exc(), language=None)
            _painel_texto(detalhe)

    st.divider()
    _rodape(detalhe, correcoes)


# ---------------------------------------------------------------------------
# APLICAÇÃO
# ---------------------------------------------------------------------------


def main():
    """Ponto de entrada da tela."""
    _mostrar_mensagem()

    if st.session_state.remessa_aberta:
        _tela_detalhe(st.session_state.remessa_aberta)
        return

    st.title("Revisar")
    st.caption(
        "Tudo que precisa de atenção: campos faltando, divergências entre "
        "documentos, documentos ausentes e conciliações pendentes."
    )

    try:
        pendencias = pipeline.listar_pendencias()
    except Exception as e:
        st.error(f"Falha ao consultar o banco: {e}")
        return

    if not pendencias:
        st.success("Nada pendente. Todas as remessas estão em ordem.")
        return

    # Resumo por tipo, para o usuário ver o volume antes de filtrar
    contagem = {}
    for p in pendencias:
        contagem[p["tipo_pendencia"]] = contagem.get(p["tipo_pendencia"], 0) + 1

    cols = st.columns(len(TIPOS_PENDENCIA))
    for col, (tipo, rotulo) in zip(cols, TIPOS_PENDENCIA.items()):
        with col:
            st.metric(rotulo, contagem.get(tipo, 0))

    st.divider()

    filtradas = _barra_filtros(pendencias)
    st.divider()
    _lista_pendencias(filtradas)


if __name__ == "__main__":
    main()
