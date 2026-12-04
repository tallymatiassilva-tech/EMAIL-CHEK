"""Persistência dos resultados de conciliação.

Grava o resultado do motor na tabela reembolsos e registra cada mudança
de status na tabela historico_conciliacao para auditoria.

CORREÇÕES APLICADAS NESTA VERSÃO:

1. CNPJ GRAVADO MESMO SEM MUDANÇA DE STATUS
Antes, quando o status e o score eram idênticos aos já gravados, a função
retornava cedo e nada era escrito — incluindo cnpj_guia e cnpj_comprovante.
Isso fazia a planilha exportada mostrar as colunas de CNPJ vazias em
remessas que já estavam conciliadas antes da extração de CNPJ existir.
Agora a idempotência considera também os campos de CNPJ: se algum deles
mudou, a gravação acontece mesmo com status e score iguais.

2. CNPJ É DADO INFORMATIVO
O motor não gera mais o status DIV_CNPJ: o CNPJ é extraído, comparado e
gravado para consulta e exportação, mas não decide o status da remessa.

3. TRÊS ESTADOS PARA cnpj_divergente
A coluna cnpj_divergente é INTEGER sem NOT NULL, então aceita NULL.
Agora o campo reflete exatamente o que a comparação conseguiu concluir:
- 1    -> os dois CNPJs foram lidos e são diferentes
- 0    -> os dois CNPJs foram lidos e são iguais
- NULL -> não houve comparação (comprovante ausente ou CNPJ não lido)
Antes, o NULL era convertido em 0, o que fazia a planilha mostrar "NAO"
para remessas que nunca foram comparadas. Muitas remessas ficam em
AGUARDANDO_REEMBOLSO esperando o comprovante do cliente chegar; nesses
casos não há como saber se os CNPJs conferem, e o banco agora registra
essa ausência de informação em vez de inventar um resultado.

4. QUITAÇÃO AGRUPADA NÃO ZERA MAIS O INDICADOR
O UPDATE de salvar_quitacao_agrupada não força mais cnpj_divergente=0.
O indicador deve refletir a comparação real dos CNPJs, não o desfecho
da conciliação.
"""

from datetime import datetime

from config import Status
from database import buscar_por_remessa, cursor
from log_manager import get_logger

log = get_logger("persistence")

SCHEMA_HISTORICO = """
CREATE TABLE IF NOT EXISTS historico_conciliacao (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    numero_remessa    TEXT NOT NULL,
    status_anterior   TEXT,
    status_novo       TEXT NOT NULL,
    score_anterior    INTEGER,
    score_novo        INTEGER,
    camada            TEXT,
    valor_quitado     REAL,
    diferenca         REAL,
    motivo            TEXT,
    criado_em         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hist_remessa ON historico_conciliacao(numero_remessa);
CREATE INDEX IF NOT EXISTS idx_hist_data    ON historico_conciliacao(criado_em);
"""

# Garante que a tabela exista uma única vez por processo, independente
# de quem chame (pipeline, dashboard, exportador, novos layouts).
_INIT_FEITO = False

# Campos de CNPJ que precisam ser gravados mesmo quando o status não muda.
# Sem isso, remessas conciliadas antes da extração de CNPJ existir ficam
# com as colunas vazias na planilha para sempre.
CAMPOS_CNPJ = ("cnpj_guia", "cnpj_comprovante", "motivo_cnpj")


def init_historico():
    """Cria a tabela de histórico se não existir."""
    from database import get_conn

    conn = get_conn()
    conn.executescript(SCHEMA_HISTORICO)
    conn.commit()


def _garantir_historico():
    """Cria a tabela historico_conciliacao na primeira chamada do processo."""
    global _INIT_FEITO
    if not _INIT_FEITO:
        init_historico()
        _INIT_FEITO = True


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _motivo(resultado: dict, lado_cliente: dict) -> str | None:
    """Escolhe o motivo mais informativo para o histórico.

    Prioridade:
    1. motivo_cnpj — divergência de CNPJ (mais específico)
    2. lado_cliente.motivo — motivo do motor de conciliação
    3. resultado.motivo — motivo genérico
    """
    # v3 - o motivo real vem antes do CNPJ. Antes o historico era dominado
    # por "CNPJ nao extraido", que e informativo, e escondia a causa da
    # pendencia (valor, data, documento ausente).
    return (
        lado_cliente.get("motivo")
        or resultado.get("motivo")
        or resultado.get("motivo_cnpj")
    )


def _e_divergente_cnpj(resultado: dict) -> bool:
    """Remessa com CNPJ divergente entre guia e comprovante."""
    return resultado.get("cnpj_divergente") in (True, 1, "True")


def _valor_divergente(resultado: dict) -> int | None:
    """Converte o indicador de divergência de CNPJ para 1, 0 ou NULL.

    O CNPJ é dado informativo: o valor gravado reflete apenas a comparação
    real entre guia e comprovante, sem influenciar o status da remessa.

    A coluna aceita três estados, e cada um tem um significado distinto:
    - 1    -> os dois CNPJs foram lidos e são diferentes
    - 0    -> os dois CNPJs foram lidos e são iguais
    - None -> não houve comparação (comprovante ausente ou CNPJ não lido)

    O None é importante: muitas remessas ficam em AGUARDANDO_REEMBOLSO
    esperando o comprovante do cliente. Sem o comprovante não existe
    comparação possível, e gravar 0 faria a planilha afirmar que os CNPJs
    conferem quando na verdade ninguém comparou nada.
    """
    if "cnpj_divergente" not in resultado:
        return None
    valor = resultado["cnpj_divergente"]
    if valor is None:
        return None
    return 1 if valor in (True, 1, "True") else 0


def _campos_cnpj_mudaram(atual: dict, resultado: dict) -> bool:
    """Indica se algum campo de CNPJ precisa ser regravado.

    Compara o que está no banco com o que o motor devolveu. Usado para
    furar a idempotência quando só o CNPJ mudou: sem isso, uma remessa já
    conciliada nunca recebe os CNPJs extraídos depois.
    """
    for campo in CAMPOS_CNPJ:
        if campo not in resultado:
            continue
        novo = resultado.get(campo)
        antigo = atual.get(campo)
        # Normaliza None e string vazia como equivalentes
        if (novo or None) != (antigo or None):
            return True
    novo_div = _valor_divergente(resultado)
    antigo_div = atual.get("cnpj_divergente")
    if antigo_div != novo_div:
        return True
    return False


# ---------------------------------------------------------------------------
# GRAVAÇÃO DO RESULTADO
# ---------------------------------------------------------------------------


def _ultimo_evento(remessa: str):
    """(status_novo, score_novo) do ultimo evento gravado para a remessa.

    O pipeline reescreve a remessa como AGUARDANDO antes de conciliar, para
    ela entrar na fila de pendentes. Isso faz o banco parecer sempre
    diferente do resultado e toda reanalise gerava uma linha nova de
    historico com a mesma transicao. O ultimo evento e a memoria do que ja
    foi registrado.
    """
    try:
        with cursor() as cur:
            cur.execute(
                """SELECT status_novo, score_novo FROM historico_conciliacao
                   WHERE numero_remessa=? ORDER BY id DESC LIMIT 1""",
                (remessa,),
            )
            linha = cur.fetchone()
            if not linha:
                return None
            return (linha["status_novo"], linha["score_novo"])
    except Exception:
        return None


def salvar_resultado(resultado: dict) -> dict:
    """Grava o resultado do motor no banco.

    Atualiza reembolsos (status, score, valores, CNPJs) e registra no
    histórico. Retorna dict com o que foi alterado.
    """
    _garantir_historico()

    remessa = resultado.get("numero_remessa")
    if not remessa:
        log.warning("Resultado sem numero_remessa, ignorado")
        return {"ok": False, "motivo": "Sem número de remessa"}

    atual = buscar_por_remessa(remessa)
    if not atual:
        log.warning("Remessa %s não encontrada no banco", remessa)
        return {"ok": False, "motivo": "Remessa não encontrada"}

    status_anterior = atual.get("status")
    score_anterior = atual.get("score") or 0
    status_novo = resultado.get("status_final") or Status.REVISAO
    score_novo = resultado.get("score_final") or 0

    # Idempotência: mesmo status e mesmo score = nada a fazer.
    # EXCEÇÃO: se algum campo de CNPJ mudou, grava mesmo assim. Sem isso,
    # remessas conciliadas antes da extração de CNPJ existir nunca
    # receberiam os CNPJs e a planilha mostraria as colunas vazias.
    estado_igual = status_anterior == status_novo and score_anterior == score_novo
    if estado_igual and not _campos_cnpj_mudaram(atual, resultado):
        log.info(
            "Remessa %s já está em %s com score %s — ignorado",
            remessa,
            status_novo,
            score_novo,
        )
        return {"ok": True, "alterado": False, "motivo": "Estado idêntico"}

    # Extrai dados do lado cliente para atualizar valores
    lado_cliente = resultado.get("lado_cliente") or {}
    valor_quitado = lado_cliente.get("valor_quitado")
    diferenca = lado_cliente.get("diferenca")
    camada = lado_cliente.get("camada")

    # Atualiza a tabela reembolsos
    campos = {
        "status": status_novo,
        "score": score_novo,
        "data_atualizacao": _agora(),
    }

    if valor_quitado:
        campos["valor_reembolso_cliente"] = valor_quitado
    if lado_cliente.get("valor_comprovante") and not valor_quitado:
        campos["valor_reembolso_cliente"] = lado_cliente["valor_comprovante"]

    # Campos de CNPJ. Quando o resultado traz a chave, usa o valor. Quando
    # não traz, preserva o que já está no banco.
    for campo_cnpj in CAMPOS_CNPJ:
        if campo_cnpj in resultado:
            campos[campo_cnpj] = resultado[campo_cnpj]

    # cnpj_divergente é sempre recalculado: nunca fica com o valor antigo.
    # Pode ser 1, 0 ou None (NULL no banco).
    campos["cnpj_divergente"] = _valor_divergente(resultado)

    sets = ",".join(f"{k}=?" for k in campos)
    with cursor() as cur:
        cur.execute(
            f"UPDATE reembolsos SET {sets} WHERE numero_remessa=?",
            list(campos.values()) + [remessa],
        )

    # Registra no histórico apenas quando o estado de negócio mudou.
    # Atualização só de CNPJ não gera linha nova de auditoria.
    # Reprocessamento também não: o reset para AGUARDANDO faz o banco
    # sempre parecer diferente, então a referência é o último evento.
    _evento_igual = _ultimo_evento(remessa) == (status_novo, score_novo)
    if not estado_igual and not _evento_igual:
        with cursor() as cur:
            cur.execute(
                """INSERT INTO historico_conciliacao
                   (numero_remessa, status_anterior, status_novo,
                    score_anterior, score_novo, camada,
                    valor_quitado, diferenca, motivo, criado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    remessa,
                    status_anterior,
                    status_novo,
                    score_anterior,
                    score_novo,
                    camada,
                    valor_quitado,
                    diferenca,
                    _motivo(resultado, lado_cliente),
                    _agora(),
                ),
            )

    if estado_igual or _evento_igual:
        log.info(
            "Remessa %s: estado já registrado em %s — sem evento novo",
            remessa,
            status_novo,
        )
    else:
        log.info(
            "Remessa %s: %s -> %s (score %s -> %s)",
            remessa,
            status_anterior,
            status_novo,
            score_anterior,
            score_novo,
        )

    return {
        "ok": True,
        "alterado": True,
        "remessa": remessa,
        "status_anterior": status_anterior,
        "status_novo": status_novo,
        "score_anterior": score_anterior,
        "score_novo": score_novo,
        "apenas_cnpj": estado_igual,
    }


# ---------------------------------------------------------------------------
# QUITAÇÃO DE MÚLTIPLOS REEMBOLSOS (comprovante agrupado)
# ---------------------------------------------------------------------------


def _valor_item(item: dict) -> float:
    """Valor do reembolso de um item, com fallback.

    valor_reembolso_esperado vem da planilha do cliente e fica NULL quando
    a remessa entrou so pelos PDFs. Sem fallback, o historico gravava NULL
    em valor_quitado e a diferenca saia igual ao valor inteiro.
    """
    for chave in (
        "valor_reembolso_esperado",
        "valor_reembolso_cliente",
        "valor_guia",
    ):
        v = item.get(chave)
        if v is None:
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return 0.0


def salvar_quitacao_agrupada(resultado: dict) -> dict:
    """Quando um comprovante quita N reembolsos, atualiza todos de uma vez.

    O CNPJ é informativo e não bloqueia mais o agrupamento: o indicador
    cnpj_divergente é gravado como veio do motor, e a quitação segue o
    fluxo normal por valor e data.
    """
    _garantir_historico()

    lado_cliente = resultado.get("lado_cliente") or {}
    quitados = lado_cliente.get("quitados") or []
    if not quitados:
        return salvar_resultado(resultado)

    alterados = []
    ignorados = []

    for item in quitados:
        # numero_remessa é o identificador de negócio. O id numérico da
        # tabela NÃO serve aqui: buscar_por_remessa espera o número da
        # remessa, não o id.
        remessa = item.get("numero_remessa")
        if not remessa:
            ignorados.append(item.get("id"))
            log.warning(
                "Item quitado sem numero_remessa (id=%s) — ignorado",
                item.get("id"),
            )
            continue

        remessa = str(remessa)
        atual = buscar_por_remessa(remessa)
        if not atual:
            ignorados.append(remessa)
            log.warning("Remessa %s do agrupamento não encontrada", remessa)
            continue

        status_anterior = atual.get("status")
        score_anterior = atual.get("score") or 0
        # Score real do motor. Antes era 100 fixo, o que registrava uma
        # combinacao unica (95) como se fosse match exato.
        score_novo = (
            resultado.get("score_final")
            or lado_cliente.get("score")
            or 100
        )
        valor_item = _valor_item(item)

        # Mesmo criterio do salvar_resultado: reprocessamento nao gera
        # evento. O pipeline reescreve a remessa como AGUARDANDO antes de
        # conciliar, entao comparar com o banco sempre difere.
        if _ultimo_evento(remessa) == (Status.CONFERIDO, score_novo):
            log.info("Remessa %s: quitacao ja registrada — sem evento novo", remessa)
            continue

        with cursor() as cur:
            cur.execute(
                """UPDATE reembolsos
                   SET status=?, score=?, data_atualizacao=?
                   WHERE numero_remessa=?""",
                (Status.CONFERIDO, score_novo, _agora(), remessa),
            )
            cur.execute(
                """INSERT INTO historico_conciliacao
                   (numero_remessa, status_anterior, status_novo,
                    score_anterior, score_novo, camada,
                    valor_quitado, diferenca, motivo, criado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    remessa,
                    status_anterior,
                    Status.CONFERIDO,
                    score_anterior,
                    score_novo,
                    lado_cliente.get("camada"),
                    valor_item,
                    lado_cliente.get("diferenca"),
                    "Quitado por comprovante agrupado",
                    _agora(),
                ),
            )
        alterados.append(remessa)

    log.info(
        "Quitação agrupada: %d reembolsos atualizados, %d ignorados",
        len(alterados),
        len(ignorados),
    )

    return {
        "ok": True,
        "alterado": bool(alterados),
        "quitados": alterados,
        "ignorados": ignorados,
    }


# ---------------------------------------------------------------------------
# CONSULTAS DE AUDITORIA
# ---------------------------------------------------------------------------


def historico_remessa(numero_remessa: str) -> list[dict]:
    """Retorna todas as mudanças de status de uma remessa."""
    _garantir_historico()
    with cursor() as cur:
        cur.execute(
            """SELECT * FROM historico_conciliacao
               WHERE numero_remessa=?
               ORDER BY criado_em DESC""",
            (numero_remessa,),
        )
        return [dict(r) for r in cur.fetchall()]


def historico_recente(limite: int = 100) -> list[dict]:
    """Retorna as últimas N mudanças de status do sistema."""
    _garantir_historico()
    with cursor() as cur:
        cur.execute(
            """SELECT * FROM historico_conciliacao
               ORDER BY criado_em DESC LIMIT ?""",
            (limite,),
        )
        return [dict(r) for r in cur.fetchall()]


def estatisticas_por_status() -> dict:
    """Conta reembolsos por status atual."""
    with cursor() as cur:
        cur.execute("SELECT status, COUNT(*) c FROM reembolsos GROUP BY status")
        return {r["status"]: r["c"] for r in cur.fetchall()}


def estatisticas_por_camada() -> dict:
    """Conta quantas conciliações caíram em cada camada."""
    _garantir_historico()
    with cursor() as cur:
        cur.execute(
            """SELECT camada, COUNT(*) c FROM historico_conciliacao
               WHERE camada IS NOT NULL GROUP BY camada"""
        )
        return {r["camada"]: r["c"] for r in cur.fetchall()}
