"""Sistema de reembolsos Jadlog no Streamlit — quatro telas por função.

1. Entrada    — coletar do Outlook, prévia e processar o lote
2. Pendências — fila única: filtros, detalhe, correção e reprocessamento
3. Consulta   — dashboard, estatísticas e layouts treinados
4. Manutenção — exportar para Excel e backup do banco

O que mudou em relação à versão de 12 páginas:

- Doze páginas espelhavam os scripts do projeto. Quatro telas espelham o
  trabalho: o que entrou, o que precisa de mim, como está e como fecho o dia.
- _converter: antes "28.47" virava 2847.00, porque o ponto era removido
  antes da troca da vírgula. Agora aceita 28.47, 28,47 e 1.234,56.
- As chaves dos campos incluem a remessa: digitar na remessa A não
  aparecia mais ao abrir a B.
- O detalhe usa st.form e lê tudo do banco. Antes, cada tecla digitada
  disparava um rerun que refazia OCR de três PDFs (~9s por caractere).
- uf, numero_nf, cliente e tributo entraram no painel de correção.
- Campos corrigidos à mão aparecem marcados e sobrevivem ao reprocessar.
- O dashboard é desenhado com st.metric; a função antiga só imprimia no
  terminal, então a tela ficava vazia.

Rodar: python -m streamlit run main.py
"""

from __future__ import annotations

import time
from pathlib import Path

import streamlit as st

import database as db
import persistence as ps
import pipeline
from config import (
    CAMPO_BAIXA,
    CAMPO_NAO_LIDO,
    CAMPO_OK,
    EMAIL_MAX_AGE_DAYS,
    PASTA_ANEXOS_PADRAO,
    PEND_CAMPO,
    PEND_CONCILIACAO,
    PEND_DIVERGENCIA,
    PEND_DOCUMENTO,
    Status,
)

st.set_page_config(page_title="Reembolsos Jadlog", page_icon="📦", layout="wide")


# >>> tela baixas
def _tela_baixas():
    """Tela gerada de telas/baixas.json pelo criar_tela.py."""
    try:
        from telas import renderizar
    except Exception as e:
        st.error("Nao consegui carregar telas/: %s" % e)
        return
    renderizar("baixas")


TELAS = ["1. Entrada", "2. Pendências", "3. Consulta", "4. Manutenção", "5. Baixas"]

CORES_ESTADO = {CAMPO_OK: "#1a7f37", CAMPO_BAIXA: "#bf8700", CAMPO_NAO_LIDO: "#cf222e"}
TEXTO_ESTADO = {
    CAMPO_OK: "ok",
    CAMPO_BAIXA: "baixa confiança",
    CAMPO_NAO_LIDO: "não lido",
}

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

# (nome enviado ao pipeline, rótulo na tela, coluna no banco)
# Os três primeiros nomes diferem da coluna: o pipeline traduz.
CAMPOS_PAINEL = [
    ("numero_nf", "NF", "numero_nf"),
    ("cliente", "Cliente", "cliente"),
    ("uf", "UF", "uf"),
    ("tributo", "Tributo", "tributo"),
    ("cnpj", "CNPJ da guia", "cnpj_guia"),
    ("numero_guia", "Guia", "numero_guia"),
    ("valor_guia", "Valor da guia", "valor_guia"),
    ("data_emissao", "Emissão", "data_emissao"),
    ("data_vencimento", "Vencimento", "data_vencimento"),
    ("valor_pago_jadlog", "Pago pela Jadlog", "valor_pago_jadlog"),
    ("data_pagamento_jadlog", "Data do pagamento", "data_pagamento_jadlog"),
    ("valor_reembolso", "Reembolso do cliente", "valor_reembolso_cliente"),
    ("data_reembolso", "Data do reembolso", "data_reembolso_cliente"),
]


# ---------------------------------------------------------------- inicialização
@st.cache_resource
def _iniciar_banco():
    db.init_db()
    try:
        ps.init_historico()
    except Exception:
        pass
    return True


_iniciar_banco()


def _estado():
    padroes = {
        "tela": TELAS[0],
        "remessa_aberta": None,
        "mensagem": None,
        "pasta_anexos": str(PASTA_ANEXOS_PADRAO),
        "emails_previa": None,
        "pasta_previa": None,
        "resultado_lote": None,
        "textos": {},
    }
    for chave, valor in padroes.items():
        st.session_state.setdefault(chave, valor)


_estado()


# ------------------------------------------------------------------- utilitários
def _badge(texto: str, cor: str) -> str:
    return (
        f'<span style="background:{cor};color:#fff;padding:2px 8px;'
        f'border-radius:10px;font-size:12px;font-weight:600;">{texto}</span>'
    )


def _badge_estado(estado: str) -> str:
    return _badge(TEXTO_ESTADO.get(estado, estado), CORES_ESTADO.get(estado, "#6e7781"))


def _badge_tipo(tipo: str) -> str:
    return _badge(TIPOS_PENDENCIA.get(tipo, tipo), CORES_TIPO.get(tipo, "#6e7781"))


def _num(v):
    """Converte valor monetario em float. O banco grava valor como TEXTO.

    "13,42"       -> 13.42
    "1.342,00"    -> 1342.0
    "R$ 1.342,00" -> 1342.0
    None ou ""    -> 0.0

    Sem isso, sum() comeca em 0 (int) e quebra ao somar str:
    TypeError: unsupported operand type(s) for +: 'int' and 'str'
    """
    import re as _re
    if v is None or v == "" or isinstance(v, bool):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = _re.sub(r"[R$\s]", "", str(v))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def _reais(valor) -> str:
    if valor in (None, ""):
        return "—"
    try:
        return (
            f"R$ {float(valor):,.2f}".replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )
    except (TypeError, ValueError):
        return str(valor)


def _flash():
    """Mostra a mensagem da última ação, uma vez."""
    msg = st.session_state.mensagem
    if not msg:
        return
    tipo, texto = msg
    {"success": st.success, "warning": st.warning}.get(tipo, st.error)(texto)
    st.session_state.mensagem = None


def _aviso_erro(e: Exception):
    st.error(f"Erro: {e}")
    st.caption("A tela continua funcionando. Detalhe no log.")


def _converter(campo: str, texto: str):
    """Converte o texto digitado para o tipo certo do campo.

    Antes o ponto era removido sempre: "28.47" virava 2847.00.
    """
    t = (texto or "").strip().replace("R$", "").replace(" ", "")
    if not t:
        return ""
    if campo.startswith("valor"):
        if "," in t and "." in t:
            # Com os dois separadores, o ultimo manda: 1.234,56 e 1234.56.
            if t.rfind(",") > t.rfind("."):
                t = t.replace(".", "").replace(",", ".")
            else:
                t = t.replace(",", "")
        elif "," in t:
            t = t.replace(",", ".")
        try:
            return round(float(t), 2)
        except ValueError:
            return texto.strip()
    if campo == "cnpj":
        return "".join(c for c in t if c.isdigit())
    return t


def _normalizar(campo: str, valor) -> str:
    """Forma comparável, para saber se o campo realmente mudou."""
    if valor in (None, ""):
        return ""
    if campo.startswith("valor"):
        try:
            return f"{float(valor):.2f}"
        except (TypeError, ValueError):
            return str(valor).strip()
    if campo.startswith("cnpj"):
        return "".join(c for c in str(valor) if c.isdigit())
    return str(valor).strip()


def _manuais(row: dict) -> set:
    """Colunas marcadas como corrigidas à mão."""
    import json

    bruto = row.get("campos_manuais")
    if not bruto:
        return set()
    try:
        dados = json.loads(bruto)
    except (ValueError, TypeError):
        return set()
    return set(dados) if isinstance(dados, dict) else set()


# =============================================================== 1. ENTRADA
def _tela_entrada():
    st.title("Entrada")
    st.caption("Coletar anexos do Outlook e processar o lote — na mesma tela.")
    _flash()

    with st.expander("Coletar anexos do Outlook", expanded=True):
        _coleta()

    st.divider()

    with st.expander("Processar o lote", expanded=True):
        _processar()


def _coleta():
    from outlook_reader import (
        OutlookIndisponivel,
        coletar_todos,
        listar_emails_recursivo,
        listar_emails_reembolso,
        listar_pastas,
        validar_pasta_destino,
    )

    try:
        pastas = listar_pastas()
    except OutlookIndisponivel as e:
        st.error(f"Outlook indisponível: {e}")
        st.caption("Verifique se o Outlook está aberto e tente novamente.")
        return
    except Exception as e:
        _aviso_erro(e)
        return

    if not pastas:
        st.warning("Nenhuma pasta encontrada no Outlook.")
        return

    opcoes = {}
    for p in pastas:
        qtd = p["total_itens"] if p["total_itens"] >= 0 else "?"
        opcoes[f"{'   ' * p['nivel']}{p['nome']} ({qtd} itens)"] = p["caminho"]

    col_pasta, col_destino = st.columns([3, 2])
    with col_pasta:
        escolha = st.selectbox("Pasta de leitura", options=list(opcoes.keys()), index=0)
        caminho_pasta = opcoes[escolha]
        recursivo = st.checkbox(
            "Varrer também as subpastas",
            value=False,
            help="Marque para ler a pasta escolhida e tudo abaixo dela.",
        )
    with col_destino:
        destino_txt = st.text_input(
            "Destino dos anexos",
            value=st.session_state.pasta_anexos,
            help="Caminho absoluto (D:\\Reembolsos) ou relativo (data\\Anexos).",
        )
        st.session_state.pasta_anexos = destino_txt
        try:
            destino = validar_pasta_destino(destino_txt)
            st.caption(f"Destino: {destino}")
        except ValueError as e:
            st.error(f"Destino inválido: {e}")
            return

    # A prévia pertence a uma pasta. Trocar de pasta invalida a anterior.
    if st.session_state.pasta_previa != caminho_pasta:
        st.session_state.emails_previa = None
        st.session_state.pasta_previa = None

    col_btn1, col_btn2 = st.columns([1, 3])
    with col_btn1:
        carregar = st.button("Carregar prévia", use_container_width=True)
    if carregar:
        with st.spinner("Lendo e-mails..."):
            try:
                emails = (
                    listar_emails_recursivo(caminho_pasta)
                    if recursivo
                    else listar_emails_reembolso(caminho_pasta)
                )
            except OutlookIndisponivel as e:
                st.error(f"Outlook indisponível: {e}")
                return
            except Exception as e:
                _aviso_erro(e)
                return
        st.session_state.emails_previa = emails
        st.session_state.pasta_previa = caminho_pasta

    emails = st.session_state.emails_previa
    if emails is None:
        st.info("Clique em 'Carregar prévia' para ver o que será baixado.")
        return
    if not emails:
        st.warning("Nenhum e-mail de reembolso encontrado nessa pasta.")
        return

    por_remessa = {}
    for e in emails:
        por_remessa.setdefault(e["remessa"], []).append(e)

    total_anexos = sum(max(int(e.get("anexos") or 0), 0) for e in emails)
    ja_processados = sum(
        1 for e in emails if db.email_ja_processado(e["entry_id"])
    )

    novos = len(emails) - ja_processados
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("E-mails", len(emails))
    c2.metric("Remessas", len(por_remessa))
    c3.metric("Anexos", total_anexos)
    c4.metric("Novos", novos)
    st.caption(
        f"{ja_processados} e-mail(s) já processado(s) serão ignorados. "
        f"Período: últimos {EMAIL_MAX_AGE_DAYS} dias."
    )

    if novos == 0:
        st.success("Todos os e-mails já foram processados antes. Nada a fazer.")
        return

    linhas = [
        {
            "Remessa": r,
            "E-mails": len(l),
            "Anexos": sum(
                max(int(e.get("anexos") or 0), 0) for e in l
            ),
        }
        for r, l in list(por_remessa.items())[:15]
    ]
    st.dataframe(linhas, use_container_width=True, hide_index=True)
    if len(por_remessa) > 15:
        st.caption(f"... e mais {len(por_remessa) - 15} remessas.")

    if st.button("Confirmar download", type="primary"):
        with st.spinner("Baixando anexos... isso pode levar alguns minutos."):
            try:
                resultado = coletar_todos(caminho_pasta, destino, recursivo=recursivo)
            except Exception as e:
                _aviso_erro(e)
                return
        if not resultado.get("ok"):
            st.error(f"Erro: {resultado.get('erro')}")
            return
        remessas = resultado.get("remessas", {})
        total = sum(len(r["anexos"]) for r in remessas.values())
        pulados = sum(1 for r in remessas.values() if r.get("pulado"))
        st.session_state.emails_previa = None
        st.session_state.pasta_previa = None
        st.session_state.mensagem = (
            "success",
            f"Coleta concluída: {resultado['total_emails']} e-mail(s), "
            f"{len(remessas)} remessa(s), {total} anexo(s), {pulados} pulada(s).",
        )
        st.rerun()


def _processar():
    pasta_txt = st.text_input(
        "Pasta raiz com as remessas",
        value=st.session_state.pasta_anexos,
        help="Cada subpasta é uma remessa.",
        key="pasta_processar",
    )
    pasta = Path(pasta_txt)
    if not pasta.is_dir():
        st.error(f"Pasta não encontrada: {pasta}")
        return

    subpastas = sorted(p for p in pasta.iterdir() if p.is_dir())
    if not subpastas:
        st.warning("Nenhuma subpasta de remessa encontrada.")
        return

    c1, c2 = st.columns([1, 3])
    c1.metric("Remessas na pasta", len(subpastas))
    c2.caption("O OCR demora. Acompanhe o log no terminal durante o processamento.")

    if st.button("Processar tudo", type="primary"):
        inicio = time.time()
        with st.spinner(f"Processando {len(subpastas)} remessas..."):
            try:
                resultado = pipeline.processar_pasta_raiz(pasta)
            except Exception as e:
                _aviso_erro(e)
                return
        st.session_state.resultado_lote = resultado
        st.session_state.textos = {}
        st.session_state.mensagem = (
            "success",
            f"Lote concluído em {time.time() - inicio:.0f}s: "
            f"{resultado.get('completas', 0)} completas, "
            f"{resultado.get('incompletas', 0)} incompletas, "
            f"{resultado.get('erros', 0)} erros.",
        )
        st.rerun()

    resultado = st.session_state.resultado_lote
    if not resultado:
        return

    st.divider()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total", resultado.get("total", 0))
    m2.metric("Completas", resultado.get("completas", 0))
    m3.metric("Incompletas", resultado.get("incompletas", 0))
    m4.metric("Erros", resultado.get("erros", 0))

    problemas = [
        r
        for r in resultado.get("resultados", [])
        if not r.get("ok") or not r.get("completa")
    ]
    if not problemas:
        st.success("Todas as remessas foram lidas por completo.")
        return

    if resultado.get("incompletas"):
        st.info("As incompletas aparecem em Pendências, com os campos a corrigir.")

    st.subheader(f"Remessas com pendência ({len(problemas)})")
    linhas = [
        {
            "Remessa": r.get("remessa", "—"),
            "Situação": "ERRO" if not r.get("ok") else "INCOMPLETA",
            "Detalhe": r.get("motivo") or "campo não lido",
            "Formato": r.get("formato_guia") or "—",
        }
        for r in problemas[:200]
    ]
    st.dataframe(linhas, use_container_width=True, hide_index=True)
    if len(problemas) > 200:
        st.caption(f"Mostrando 200 de {len(problemas)}. O restante está no log.")


# ============================================================ 2. PENDÊNCIAS
def _tela_pendencias():
    _flash()

    if st.session_state.remessa_aberta:
        _detalhe(st.session_state.remessa_aberta)
        return

    st.title("Pendências")
    st.caption(
        "Tudo que precisa de atenção: campos faltando, divergências, "
        "documentos ausentes e conciliação pendente."
    )

    try:
        pendencias = pipeline.listar_pendencias()
    except Exception as e:
        _aviso_erro(e)
        return

    if not pendencias:
        st.success("Nada pendente. Todas as remessas estão em ordem.")
        _reprocessar_em_lote(expandido=False)
        return

    contagem = {}
    for p in pendencias:
        contagem[p["tipo_pendencia"]] = contagem.get(p["tipo_pendencia"], 0) + 1
    cols = st.columns(len(TIPOS_PENDENCIA))
    for col, (tipo, rotulo) in zip(cols, TIPOS_PENDENCIA.items()):
        col.metric(rotulo, contagem.get(tipo, 0))

    st.divider()
    filtradas = _filtros(pendencias)
    st.divider()
    _lista_pendencias(filtradas)
    _reprocessar_em_lote(expandido=False)


def _filtros(pendencias):
    col1, col2, col3, col4 = st.columns([2, 2, 2, 2])
    with col1:
        tipos = sorted({p["tipo_pendencia"] for p in pendencias})
        tipos_ok = st.multiselect(
            "Tipo de pendência",
            options=tipos,
            default=tipos,
            format_func=lambda t: TIPOS_PENDENCIA.get(t, t),
        )
    with col2:
        clientes = sorted({p.get("cliente") or "—" for p in pendencias})
        clientes_ok = st.multiselect("Cliente", options=clientes, default=[])
    with col3:
        formatos = sorted({p.get("formato_guia") or "—" for p in pendencias})
        formatos_ok = st.multiselect("Formato da guia", options=formatos, default=[])
    with col4:
        busca = st.text_input("Buscar remessa", placeholder="número ou parte dele")

    filtradas = []
    for p in pendencias:
        if p["tipo_pendencia"] not in tipos_ok:
            continue
        if clientes_ok and (p.get("cliente") or "—") not in clientes_ok:
            continue
        if formatos_ok and (p.get("formato_guia") or "—") not in formatos_ok:
            continue
        if busca and busca.strip() not in str(p.get("numero_remessa", "")):
            continue
        filtradas.append(p)

    st.caption(f"{len(filtradas)} pendência(s) de {len(pendencias)} no total.")
    return filtradas


def _lista_pendencias(pendencias):
    if not pendencias:
        st.info("Nenhuma pendência com os filtros atuais.")
        return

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
            st.markdown(_reais(primeiro.get("valor_guia")))
            st.caption(f"Formato: {primeiro.get('formato_guia') or '—'}")
        with col4:
            if st.button("Abrir", key=f"abrir_{remessa}", use_container_width=True):
                st.session_state.remessa_aberta = remessa
                st.rerun()
        st.divider()


def _reprocessar_em_lote(expandido=True):
    """Reprocessa remessas que ainda dependem de nova leitura."""
    status_alvo = (
        Status.INCOMPLETA,
        Status.REVISAO,
        Status.DIV_CNPJ,
        Status.DIV_NF,
        Status.DIV_VALOR,
        Status.DIV_DATA,
        Status.AGUARDANDO,
    )
    with db.cursor() as cur:
        cur.execute(
            f"""SELECT numero_remessa, status, cliente FROM reembolsos
                WHERE status IN ({",".join("?" * len(status_alvo))})
                ORDER BY data_atualizacao DESC, id DESC""",
            status_alvo,
        )
        registros = [dict(r) for r in cur.fetchall()]

    with st.expander(f"Reprocessar remessas ({len(registros)})", expanded=expandido):
        if not registros:
            st.caption("Nenhuma remessa em status reprocessável.")
            return
        opcoes = {
            f"{r['numero_remessa']} — {r.get('status')} — {r.get('cliente') or '—'}": r[
                "numero_remessa"
            ]
            for r in registros
        }
        escolhidos = st.multiselect(
            "Selecione", options=list(opcoes.keys()), default=[], key="reproc_sel"
        )
        if not escolhidos:
            st.caption("Selecione ao menos uma remessa.")
            return
        if st.button("Reprocessar selecionadas", type="primary"):
            numeros = [opcoes[e] for e in escolhidos]
            progresso = st.progress(0.0, text="Reprocessando...")
            detalhes, falhas = [], 0
            for i, numero in enumerate(numeros, 1):
                try:
                    res = pipeline.reprocessar(numero)
                except Exception as e:
                    res = {"ok": False, "motivo": str(e)}
                if not res.get("ok"):
                    falhas += 1
                detalhes.append(
                    {
                        "Remessa": numero,
                        "Situação": "OK" if res.get("ok") else "ERRO",
                        "Status": res.get("status") or "—",
                        "Detalhe": res.get("motivo") or "",
                    }
                )
                progresso.progress(i / len(numeros), text=f"{i}/{len(numeros)}")
            progresso.progress(1.0, text="Concluído")
            st.session_state.textos = {}
            st.session_state.mensagem = (
                "success" if falhas == 0 else "warning",
                f"Processadas: {len(numeros) - falhas} | Falhas: {falhas}",
            )
            st.dataframe(detalhes, use_container_width=True, hide_index=True)


def _detalhe(remessa: str):
    """Detalhe de uma remessa. Lê tudo do banco; OCR só sob demanda."""
    if st.button("← Voltar para a lista"):
        st.session_state.remessa_aberta = None
        st.rerun()

    _flash()

    row = db.buscar_por_remessa(remessa)
    if not row:
        st.error("Remessa não encontrada no banco.")
        return

    manuais = _manuais(row)

    st.title(f"Remessa {remessa}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Status", row.get("status") or "—")
    c2.metric("Formato", row.get("formato_guia") or "—")
    c3.metric("Score", row.get("score") or 0)
    c4.metric("Reembolso", _reais(row.get("valor_reembolso_cliente")))

    if row.get("motivo_incompleta"):
        st.warning(f"O que falta: {row['motivo_incompleta']}")
    if manuais:
        st.info(
            f"{len(manuais)} campo(s) corrigido(s) à mão: {', '.join(sorted(manuais))}. "
            "Estes valores prevalecem sobre a leitura do PDF."
        )

    st.divider()
    if "zoom_docs_valor" not in st.session_state:
        st.session_state.zoom_docs_valor = 1.0

    _zm, _zv, _zp, _zc = st.columns([1, 1, 1, 2])
    if _zm.button("-", key="zoom_menos", help="Diminuir os documentos"):
        st.session_state.zoom_docs_valor = max(
            1.0, round(st.session_state.zoom_docs_valor - 0.5, 1))
    if _zp.button("+", key="zoom_mais", help="Aumentar os documentos"):
        st.session_state.zoom_docs_valor = min(
            4.0, round(st.session_state.zoom_docs_valor + 0.5, 1))
    _zv.markdown(
        "**%d%%**" % int(round(st.session_state.zoom_docs_valor * 100)))
    _docs_cheia = _zc.checkbox(
        "Tela cheia",
        key="docs_cheia",
        help="Documentos acima dos campos, na largura toda.")
    _zoom_docs = st.session_state.zoom_docs_valor

    if _docs_cheia:
        with st.expander("Documentos originais da remessa", expanded=True):
            try:
                from visualizador import mostrar_documentos

                mostrar_documentos(remessa, colunas=1, zoom=_zoom_docs)
            except Exception as _e:
                st.warning("Visualizador indisponivel: %s" % _e)
        st.divider()
        _form_campos(remessa, row, manuais)
    else:
        _col_campos, _col_docs = st.columns([1, 1.4], gap="large")
        with _col_campos:
            _form_campos(remessa, row, manuais)
        with _col_docs:
            with st.expander("Documentos originais da remessa", expanded=True):
                try:
                    from visualizador import mostrar_documentos

                    mostrar_documentos(remessa, colunas=2, zoom=_zoom_docs)
                except Exception as _e:
                    st.warning("Visualizador indisponivel: %s" % _e)

    st.divider()
    from registro import controle_baixa

    controle_baixa(remessa, row)

    st.divider()
    col_a, col_b, col_c = st.columns([1, 1, 3])
    with col_a:
        if st.button("Reprocessar", use_container_width=True):
            with st.spinner("Relendo os documentos..."):
                res = pipeline.reprocessar(remessa)
            st.session_state.textos.pop(remessa, None)
            st.session_state.mensagem = (
                ("success", f"Reprocessado. Status: {res.get('status')}")
                if res.get("ok")
                else ("error", f"Falha: {res.get('motivo')}")
            )
            st.rerun()
    with col_b:
        if st.button(
            "Limpar marcação manual",
            use_container_width=True,
            disabled=not manuais,
            help="Volta estes campos a seguir a leitura do PDF no próximo reprocessamento.",
        ):
            pipeline.limpar_campos_manuais(remessa)
            st.session_state.mensagem = ("success", "Marcação manual removida.")
            st.rerun()
    _classificar_agrupado(remessa)


def _classificar_agrupado(remessa: str):
    """Classifica a remessa como pagamento agrupado, por decisao manual.

    Marcado    -> PAGAMENTO_AGRUPADO_CONFERIDO, fora de STATUS_EM_REVISAO:
                  a remessa sai das Pendencias.
    Desmarcado -> PAGAMENTO_AGRUPADO, dentro de STATUS_EM_REVISAO:
                  a remessa continua na fila, identificada como agrupada.

    A decisao fica em campos_manuais['status_manual']. O botao
    'Limpar marcacao manual' a remove, mas nao devolve o status anterior.
    """
    import json
    from datetime import datetime

    from config import Status

    st.divider()
    st.caption("Classificacao manual de conciliacao")
    conferido = st.checkbox(
        "Ja conferido: retirar das pendencias",
        value=True,
        key="agrup_conf_%s" % remessa,
    )
    if not st.button(
        "Pagamento agrupado",
        key="agrup_btn_%s" % remessa,
    ):
        return

    novo = Status.AGRUPADO_CONF if conferido else Status.AGRUPADO
    try:
        manuais = pipeline._ler_campos_manuais(remessa) or {}
        manuais["status_manual"] = novo
        with db.cursor() as cur:
            cur.execute(
                "UPDATE reembolsos SET status=?, campos_manuais=?, "
                "data_atualizacao=? WHERE numero_remessa=?",
                (
                    novo,
                    json.dumps(manuais, ensure_ascii=False, default=str),
                    datetime.now().isoformat(timespec="seconds"),
                    remessa,
                ),
            )
    except Exception as e:
        st.session_state.mensagem = (
            "error", "Nao consegui classificar: %s" % e)
        st.rerun()

    st.session_state.remessa_aberta = None
    st.session_state.mensagem = (
        "success",
        remessa + " classificada como " + novo + ".",
    )
    st.rerun()


def _form_campos(remessa: str, row: dict, manuais: set):
    """Formulário de correção.

    st.form importa aqui: sem ele, cada tecla digitada dispara um rerun do
    script inteiro. A gravação acontece só no submit.
    """
    st.subheader("Campos")
    st.caption("Deixe em branco para não alterar. Valores aceitam 28,47 e 28.47.")

    with st.form(f"form_{remessa}"):
        entradas = {}
        colunas = st.columns(3)
        for i, (campo, rotulo, coluna) in enumerate(CAMPOS_PAINEL):
            with colunas[i % 3]:
                valor = row.get(coluna)
                entradas[campo] = st.text_input(
                    rotulo,
                    value="" if valor in (None, "") else str(valor),
                    key=f"f_{remessa}_{campo}",
                )
                if coluna in manuais:
                    st.caption("corrigido à mão")
        enviar = st.form_submit_button("Salvar correções", type="primary")

    if not enviar:
        return

    correcoes = {}
    for campo, bruto, coluna in CAMPOS_PAINEL:
        if not (bruto or "").strip():
            continue
        novo = _converter(campo, bruto)
        if _normalizar(campo, novo) != _normalizar(campo, row.get(coluna)):
            correcoes[campo] = novo

    if not correcoes:
        st.info("Nenhum campo alterado.")
        return

    res = pipeline.aplicar_correcoes(remessa, correcoes)
    if not res.get("ok"):
        st.error(f"Falha: {res.get('motivo')}")
        return

    faltando = res.get("faltando") or []
    st.session_state.mensagem = (
        ("warning", f"Salvo. Ainda falta: {', '.join(faltando)}")
        if faltando
        else ("success", f"Salvo: {', '.join(res.get('campos_corrigidos', []))}.")
    )
    st.rerun()


def _texto_pdfs(remessa: str):
    """Texto dos PDFs sob demanda: é a única parte que exige OCR."""
    guardado = st.session_state.textos.get(remessa)

    if guardado is None:
        st.subheader("Texto dos PDFs")
        st.caption("Ler os PDFs refaz o OCR e leva alguns segundos.")
        if st.button("Carregar texto dos PDFs"):
            with st.spinner("Lendo os PDFs..."):
                detalhe = pipeline.detalhar_remessa(remessa)
            st.session_state.textos[remessa] = detalhe
            st.rerun()
        return

    detalhe = guardado
    for msg in detalhe.get("divergencias") or []:
        st.warning(msg)

    st.subheader("Texto dos PDFs")
    docs = detalhe.get("documentos") or []
    if not docs:
        st.info("Nenhum documento vinculado a esta remessa.")
        return

    abas = st.tabs([d.get("arquivo", "documento") for d in docs])
    for aba, doc in zip(abas, docs):
        with aba:
            if not doc.get("existe"):
                st.warning("Arquivo não encontrado no disco.")
                continue
            if doc.get("erro"):
                st.error(f"Falha ao ler: {doc['erro']}")
                continue
            st.caption(f"Tipo: {doc.get('tipo', '—')}")
            st.code(doc.get("texto") or "(texto vazio)", language=None)


# =============================================================== 3. CONSULTA
def _tela_consulta():
    st.title("Consulta")
    st.caption("Como está o conjunto. Somente leitura.")
    _flash()

    aba_dash, aba_stats, aba_layouts = st.tabs(
        ["Dashboard", "Estatísticas", "Layouts treinados"]
    )

    with aba_dash:
        _dashboard()
    with aba_stats:
        _estatisticas()
    with aba_layouts:
        _layouts()


    st.divider()
    with st.expander("Painel ao vivo de todas as remessas", expanded=False):
        from registro import painel_ao_vivo

        painel_ao_vivo()

    st.divider()
    with st.expander("Planilha no Google Drive", expanded=False):
        from planilha_drive import tela_planilha

        tela_planilha()
def _dashboard():
    try:
        registros = db.listar()
    except Exception as e:
        _aviso_erro(e)
        return

    if not registros:
        st.info("Nenhum reembolso no banco ainda.")
        return

    total = len(registros)
    por_status = {}
    for r in registros:
        por_status[r.get("status") or "—"] = (
            por_status.get(r.get("status") or "—", 0) + 1
        )

    conferidos = por_status.get(Status.CONFERIDO, 0)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", total)
    c2.metric("Conferidos", f"{conferidos} ({conferidos / total * 100:.0f}%)")
    c3.metric("Pendentes", total - conferidos)
    c4.metric(
        "Valor reembolsado",
        _reais(sum(_num(r.get("valor_reembolso_cliente")) for r in registros)),
    )

    dias = [
        r["dias_reembolso"] for r in registros if r.get("dias_reembolso") is not None
    ]
    if dias:
        st.caption(
            f"Tempo médio entre pagamento e reembolso: "
            f"{sum(dias) / len(dias):.1f} dias ({len(dias)} remessa(s) com data)."
        )

    st.subheader("Por status")
    st.dataframe(
        sorted(
            (
                {"Status": s, "Quantidade": q, "%": f"{q / total * 100:.0f}%"}
                for s, q in por_status.items()
            ),
            key=lambda x: -x["Quantidade"],
        ),
        use_container_width=True,
        hide_index=True,
    )

    try:
        historico = ps.historico_recente(10)
    except Exception:
        historico = []
    if historico:
        st.subheader("Últimas movimentações")
        st.dataframe(
            [
                {
                    "Quando": (h.get("criado_em") or "")[:19],
                    "Remessa": h.get("numero_remessa"),
                    "De": h.get("status_anterior"),
                    "Para": h.get("status_novo"),
                }
                for h in historico
            ],
            use_container_width=True,
            hide_index=True,
        )


def _estatisticas():
    try:
        por_status = ps.estatisticas_por_status()
    except Exception as e:
        _aviso_erro(e)
        return

    if not por_status:
        st.info("Nenhum reembolso no banco ainda.")
        return

    st.subheader("Reembolsos por status")
    st.dataframe(
        [
            {"Status": s, "Quantidade": q}
            for s, q in sorted(por_status.items(), key=lambda x: -x[1])
        ],
        use_container_width=True,
        hide_index=True,
    )

    try:
        por_camada = ps.estatisticas_por_camada()
    except Exception:
        por_camada = {}
    if por_camada:
        st.subheader("Conciliações por camada")
        st.dataframe(
            [
                {"Camada": c, "Quantidade": q}
                for c, q in sorted(por_camada.items(), key=lambda x: -x[1])
            ],
            use_container_width=True,
            hide_index=True,
        )

    try:
        fila = __import__("ver_fila")._carregar()
    except Exception:
        fila = []
    st.subheader("Fila de treinamento")
    if fila:
        st.caption(f"{len(fila)} documento(s) aguardando revisão de leitura.")
        for e in fila[:20]:
            with st.expander(f"#{e.get('id')} — {e.get('tipo_documento')}"):
                st.json(e)
    else:
        st.caption("Fila vazia.")


def _layouts():
    try:
        mod = __import__("ver_layouts")
        entradas = mod._carregar()
    except Exception as e:
        _aviso_erro(e)
        return

    if not entradas:
        st.info(
            "Nenhum layout treinado ainda. Os layouts são gravados quando o "
            "pdf_reader extrai campos com rótulo identificado."
        )
        return

    st.caption(f"{len(entradas)} layout(s).")
    for e in entradas:
        try:
            st.code(mod._formatar(e), language=None)
        except Exception:
            st.json(e)


# ============================================================= 4. MANUTENÇÃO
def _tela_manutencao():
    st.title("Manutenção")
    _flash()

    st.subheader("Exportar para Excel")
    st.caption("Gera a planilha com todos os reembolsos do banco.")
    if st.button("Exportar agora", type="primary"):
        try:
            from export_excel import exportar

            arquivo = exportar(None)
            st.session_state.mensagem = ("success", f"Arquivo gerado: {arquivo}")
            st.rerun()
        except Exception as e:
            _aviso_erro(e)

    st.divider()
    st.subheader("Backup do banco")
    try:
        import backup as bk

        backups = bk.listar_backups()
    except Exception as e:
        _aviso_erro(e)
        return

    if backups:
        st.dataframe(
            [
                {
                    "Nome": b["nome"],
                    "Tamanho (KB)": b["tamanho_kb"],
                    "Modificado": b["modificado"],
                }
                for b in backups
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("Nenhum backup ainda.")

    if st.button("Criar backup agora"):
        try:
            res = bk.criar_backup("manual")
        except Exception as e:
            _aviso_erro(e)
            return
        if res.get("ok"):
            st.session_state.mensagem = (
                "success",
                f"Backup criado: {res['nome']} ({res['tamanho_kb']} KB)",
            )
            st.rerun()
        else:
            st.error(f"Erro: {res.get('motivo')}")


# ================================================================== aplicação
ROTAS = {
    "1. Entrada": _tela_entrada,
    "2. Pendências": _tela_pendencias,
    "3. Consulta": _tela_consulta,
    "4. Manutenção": _tela_manutencao,
    "5. Baixas": _tela_baixas,
}
def main():
    with st.sidebar:
        st.title("📦 Reembolsos")
        st.caption("Jadlog — retenção fiscal")
        st.divider()
        tela = st.radio(
            "Tela",
            options=TELAS,
            index=TELAS.index(st.session_state.tela)
            if st.session_state.tela in TELAS
            else 0,
            label_visibility="collapsed",
        )
        st.session_state.tela = tela
        st.divider()
        try:
            st.metric("Pendências abertas", len(pipeline.listar_pendencias()))
        except Exception:
            st.caption("Banco ainda não inicializado.")

    rota = ROTAS.get(tela)
    if not rota:
        st.error("Tela não encontrada.")
        return
    try:
        rota()
    except Exception as e:
        _aviso_erro(e)


if __name__ == "__main__":
    main()

# >>> telas geradas por criar_tela.py
try:
    from telas import registradas, renderizar as render_tela
except Exception:
    registradas = None
    render_tela = None
# <<< telas geradas
