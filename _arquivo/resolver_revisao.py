"""Resolução manual de registros em revisão.

Permite ao usuário decidir o destino de reembolsos que o motor não
conseguiu conciliar sozinho. Toda decisão é registrada no histórico.

O QUE MUDOU NESTA VERSÃO
O status INCOMPLETA entrou na lista de status que exigem decisão humana.
Antes ele não existia: a remessa com campo faltando caía em
AGUARDANDO_REEMBOLSO e não aparecia aqui. Agora aparece, e com uma
diferença importante de comportamento:

  REVISAO / DIVERGENCIAS  o motor leu tudo, mas não conseguiu casar.
                          A decisão do usuário é sobre o CASAMENTO.

  INCOMPLETA              o motor NÃO leu algum campo obrigatório.
                          A decisão do usuário é sobre a LEITURA.

Por isso o bloco de exibição da remessa INCOMPLETA mostra o motivo da
falha e o formato da guia, que são as informações que o usuário precisa
para saber se vale conferir ou reprocessar.

AÇÃO NOVA: REPROCESSAR
Para remessa INCOMPLETA, "Conferir" não faz sentido se o campo está
vazio. A ação REPROCESSAR relê a pasta original e tenta extrair de novo.
É a ação padrão sugerida para esse status.

As três ações originais continuam:
  CONFERIR    aceita como correto e marca CONFERIDO
  MANTER      deixa em revisão para depois
  DUPLICADO   marca como duplicado
"""

import json
from datetime import datetime

import database as db
import persistence as ps
from config import Status
from log_manager import get_logger

log = get_logger("resolver_revisao")

# Status que exigem decisão humana
STATUS_REVISAO = {
    Status.INCOMPLETA,
    Status.REVISAO,
    Status.DIV_VALOR,
    Status.DIV_CNPJ,
    Status.DIV_NF,
    Status.DIV_DATA,
    Status.AGRUPADO,
}

# Ações possíveis
ACAO_CONFERIR = "CONFERIR"
ACAO_MANTER = "MANTER"
ACAO_DUPLICADO = "DUPLICADO"
ACAO_REPROCESSAR = "REPROCESSAR"

MAPA_ACAO_STATUS = {
    ACAO_CONFERIR: Status.CONFERIDO,
    ACAO_MANTER: Status.REVISAO,
    ACAO_DUPLICADO: Status.DUPLICADO,
}

# Ações sugeridas por status. A tela usa para ordenar as opções.
ACOES_POR_STATUS = {
    Status.INCOMPLETA: (ACAO_REPROCESSAR, ACAO_CONFERIR, ACAO_MANTER),
    Status.REVISAO: (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO),
    Status.DIV_VALOR: (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO),
    Status.DIV_CNPJ: (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO),
    Status.DIV_NF: (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO),
    Status.DIV_DATA: (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO),
    Status.AGRUPADO: (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO),
}


def _formatar_reais(valor) -> str:
    """Formata um valor em reais. Devolve travessão quando vazio."""
    if valor is None or valor == "":
        return "—"
    try:
        return (
            f"R$ {float(valor):,.2f}".replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )
    except (TypeError, ValueError):
        return str(valor)


def listar_em_revisao() -> list[dict]:
    """Retorna todos os registros que precisam de decisão humana.

    Ordena as incompletas primeiro, porque são as que têm correção
    objetiva: reler o documento. As divergências vêm depois, porque
    exigem julgamento sobre o casamento dos valores.
    """
    registros = db.listar()
    filtrados = [r for r in registros if r.get("status") in STATUS_REVISAO]

    def _chave(registro: dict):
        incompleta = 0 if registro.get("status") == Status.INCOMPLETA else 1
        return (incompleta, registro.get("numero_remessa") or "")

    return sorted(filtrados, key=_chave)


def acoes_disponiveis(registro: dict) -> tuple[str, ...]:
    """Devolve as ações que fazem sentido para o status do registro."""
    status = registro.get("status")
    return ACOES_POR_STATUS.get(status, (ACAO_CONFERIR, ACAO_MANTER, ACAO_DUPLICADO))


def _formatar(registro: dict, indice: int) -> str:
    """Monta o bloco de exibição de um registro em revisão."""
    linhas = []
    linhas.append("─" * 70)
    linhas.append(
        f"  [{indice}] {registro.get('numero_remessa')} — {registro.get('status')}"
    )
    linhas.append("─" * 70)

    cliente = registro.get("cliente") or "sem cliente"
    cnpj = registro.get("cnpj_cliente") or "sem CNPJ"
    linhas.append(f"  Cliente: {cliente}")
    linhas.append(f"  CNPJ:    {cnpj}")

    # Remessa incompleta: o que importa é o que faltou ler
    if registro.get("status") == Status.INCOMPLETA:
        formato = registro.get("formato_guia") or "—"
        motivo = registro.get("motivo_incompleta") or "sem detalhe registrado"
        linhas.append(f"  Formato: {formato}")
        linhas.append("")
        linhas.append(f"  O que faltou: {motivo}")

    vg = registro.get("valor_guia")
    vj = registro.get("valor_pago_jadlog")
    vc = registro.get("valor_reembolso_cliente")
    ve = registro.get("valor_reembolso_esperado")

    linhas.append("")
    linhas.append(f"  Valor da guia:        {_formatar_reais(vg)}")
    linhas.append(f"  Pago pela Jadlog:     {_formatar_reais(vj)}")
    linhas.append(f"  Reembolso do cliente: {_formatar_reais(vc)}")
    linhas.append(f"  Esperado:             {_formatar_reais(ve)}")

    linhas.append("")
    linhas.append(f"  Emissão:     {registro.get('data_emissao') or '—'}")
    linhas.append(f"  Vencimento:  {registro.get('data_vencimento') or '—'}")
    linhas.append(f"  Pgto Jadlog: {registro.get('data_pagamento_jadlog') or '—'}")
    linhas.append(f"  Reembolso:   {registro.get('data_reembolso_cliente') or '—'}")

    linhas.append("")
    linhas.append(f"  Score: {registro.get('score') or 0}")

    # Mostra o motivo do último histórico, se existir
    hist = ps.historico_remessa(registro.get("numero_remessa"))
    if hist and hist[0].get("motivo"):
        linhas.append(f"  Motivo: {hist[0]['motivo']}")

    # Ações que fazem sentido para este status
    acoes = acoes_disponiveis(registro)
    if acoes:
        linhas.append("")
        linhas.append(f"  Ações: {', '.join(acoes)}")

    return "\n".join(linhas)


def _reprocessar(numero_remessa: str, observacao: str) -> dict:
    """Relê a pasta original e tenta extrair de novo.

    Usa pipeline.reprocessar(), que é o método do fluxo novo: ele relê a
    pasta, reclassifica, reextrai, reconfere e grava. O status final vem
    do próprio pipeline, não é decidido aqui.
    """
    import pipeline

    resultado = pipeline.reprocessar(numero_remessa)

    if not resultado.get("ok"):
        return {
            "ok": False,
            "motivo": resultado.get("motivo") or "Falha ao reprocessar",
        }

    status_novo = resultado.get("status") or Status.INCOMPLETA
    agora = datetime.now().isoformat(timespec="seconds")

    with db.cursor() as cur:
        cur.execute(
            """INSERT INTO historico_conciliacao
               (numero_remessa, status_anterior, status_novo,
                score_anterior, score_novo, camada,
                valor_quitado, diferenca, motivo, criado_em)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                numero_remessa,
                Status.INCOMPLETA,
                status_novo,
                resultado.get("score") or 0,
                resultado.get("score") or 0,
                "REPROCESSAMENTO",
                resultado.get("valor_reembolso_cliente"),
                0.0,
                observacao or "Reprocessamento solicitado pelo usuário",
                agora,
            ),
        )

    log.info("Reprocessamento manual em %s: -> %s", numero_remessa, status_novo)

    return {
        "ok": True,
        "remessa": numero_remessa,
        "status_anterior": Status.INCOMPLETA,
        "status_novo": status_novo,
        "completa": resultado.get("completa"),
        "motivo": resultado.get("motivo"),
    }


def aplicar_decisao(numero_remessa: str, acao: str, observacao: str = "") -> dict:
    """Aplica a decisão do usuário e registra no histórico."""
    acoes_validas = set(MAPA_ACAO_STATUS) | {ACAO_REPROCESSAR}

    if acao not in acoes_validas:
        return {"ok": False, "motivo": f"Ação inválida: {acao}"}

    atual = db.buscar_por_remessa(numero_remessa)
    if not atual:
        return {"ok": False, "motivo": f"Remessa {numero_remessa} não encontrada"}

    # Reprocessar não é decisão de status: é nova tentativa de leitura
    if acao == ACAO_REPROCESSAR:
        return _reprocessar(numero_remessa, observacao)

    status_anterior = atual.get("status")
    status_novo = MAPA_ACAO_STATUS[acao]
    agora = datetime.now().isoformat(timespec="seconds")

    # Conferir uma remessa incompleta sem campo lido seria aceitar o vazio.
    # Avisa, mas não bloqueia: o usuário pode saber o que está fazendo.
    aviso = None
    if acao == ACAO_CONFERIR and status_anterior == Status.INCOMPLETA:
        motivo = atual.get("motivo_incompleta") or "campo não lido"
        aviso = f"Conferida apesar de incompleta: {motivo}"
        log.warning("Remessa %s conferida manualmente: %s", numero_remessa, motivo)

    with db.cursor() as cur:
        cur.execute(
            """UPDATE reembolsos
               SET status=?, data_atualizacao=?
               WHERE numero_remessa=?""",
            (status_novo, agora, numero_remessa),
        )
        cur.execute(
            """INSERT INTO historico_conciliacao
               (numero_remessa, status_anterior, status_novo,
                score_anterior, score_novo, camada,
                valor_quitado, diferenca, motivo, criado_em)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                numero_remessa,
                status_anterior,
                status_novo,
                atual.get("score") or 0,
                atual.get("score") or 0,
                "DECISAO_MANUAL",
                atual.get("valor_reembolso_cliente"),
                0.0,
                observacao or aviso or f"Decisão manual: {acao}",
                agora,
            ),
        )

    log.info(
        "Decisão manual em %s: %s -> %s", numero_remessa, status_anterior, status_novo
    )

    resultado = {
        "ok": True,
        "remessa": numero_remessa,
        "status_anterior": status_anterior,
        "status_novo": status_novo,
    }

    if aviso:
        resultado["aviso"] = aviso

    return resultado
