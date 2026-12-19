"""Motor de conciliação: casa guias, pagamentos Jadlog e reembolsos do cliente.

Regras de negócio:
- Lado Jadlog: 1 comprovante = 1 guia (comparação direta de valor).
- Lado cliente: 1 comprovante pode cobrir N reembolsos.
- Cascata: match direto -> combinação única -> FIFO -> revisão manual.
- Tolerância de valor: R$ 0,01.
- Cliente paga menos -> PARCIAL com saldo pendente.
- Cliente paga mais -> DIVERGENTE para revisão manual.
- Score por critério: valor, cnpj, cliente, nf, data (pesos do config).

CNPJ É DADO INFORMATIVO, NÃO CRITÉRIO DE VALIDAÇÃO:
O CNPJ da guia e o do comprovante são extraídos e gravados para consulta
e exportação, mas NÃO decidem o status da remessa. A comparação entre eles
continua sendo calculada e devolvida em cnpj_divergente (True/False/None),
porém nenhum status é forçado por causa dela:
- CNPJ diferente NÃO gera DIV_CNPJ nem zera o score;
- CNPJ não lido NÃO rebaixa CONFERIDO para REVISAO.
O status final depende apenas de valor, data e NF, como qualquer outra
remessa. O campo cnpj_divergente serve para a planilha mostrar se os dois
CNPJs conferem, sem bloquear o fluxo.

O QUE MUDOU NESTA VERSÃO (v2)
1. FUNÇÃO conciliar(remessa) ADICIONADA
O pipeline chama conciliar(remessa), mas o motor só expunha
conciliar_remessa(guia, comp_jadlog, comp_cliente, pendentes_cliente) —
que recebe os dados já extraídos, não o número da remessa. Sem a ponte,
o pipeline caía no except ImportError e a remessa era gravada sem
conciliação nenhuma, com o log dizendo "conciliation_engine não
disponível" mesmo com o arquivo presente.

Agora conciliar(remessa) faz a ponte:
  1. busca a remessa no banco;
  2. relê os três documentos da pasta original;
  3. busca os reembolsos pendentes do mesmo CNPJ;
  4. chama conciliar_remessa() com os dados montados;
  5. devolve o resultado no formato que o persistence espera.

2. NORMALIZAÇÃO DE CNPJ E SIMILARIDADE SEM DEPENDER DO utils
O motor importava normalizar_cnpj e similaridade de utils.py. Se esse
módulo não existir ou não tiver as duas funções, o import quebra e o
motor inteiro fica indisponível. Agora as duas funções estão aqui
dentro, com fallback para o utils quando ele existir.

3. BUSCA DE PENDENTES TOLERANTE A FALHA
Se a função de busca por CNPJ não existir no database, o motor cai para
uma consulta direta na tabela. Sem isso, o lado cliente nunca rodaria.
"""

from datetime import datetime
from itertools import combinations

from config import MAX_COMBINACOES, SCORE_PESOS, TOLERANCIA_VALOR, Status, TipoDoc
from log_manager import get_logger

# Comparacao de data tolerante: aceita DD/MM/YYYY e ISO.
# As datas ficam gravadas como texto DD/MM/YYYY, o que faz "05/01/2027"
# aparecer como MENOR que "20/12/2026" numa comparacao de string.
def _dt(valor):
    """datetime de um valor de data, ou None."""
    if not valor:
        return None
    s = str(valor).strip()
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], fmt)
        except ValueError:
            continue
    return None


log = get_logger("conciliation")

# Camadas de resolução (internas do motor)
CAMADA_DIRETA = "MATCH_DIRETO"
CAMADA_UNICA = "COMBINACAO_UNICA"
CAMADA_FIFO = "FIFO"
CAMADA_MANUAL = "REVISAO_MANUAL"
CAMADA_AGUARDANDO = "AGUARDANDO_DOCUMENTO"


# ---------------------------------------------------------------------------
# UTILITÁRIOS LOCAIS
# ---------------------------------------------------------------------------


def _normalizar_cnpj(bruto) -> str:
    """Devolve o CNPJ só com dígitos, ou string vazia.

    Tenta usar utils.normalizar_cnpj quando existir, para manter o mesmo
    comportamento do resto do projeto. Se não existir, normaliza aqui.
    """
    try:
        from utils import normalizar_cnpj as _ext

        return _ext(bruto) or ""
    except (ImportError, AttributeError, TypeError):
        pass

    if not bruto:
        return ""
    digitos = "".join(c for c in str(bruto) if c.isdigit())
    return digitos if len(digitos) == 14 else ""


def _similaridade(a: str, b: str) -> float:
    """Similaridade 0-100 entre dois textos.

    Tenta usar utils.similaridade quando existir. Se não existir, usa
    uma razão simples de sequência, suficiente para o corte de 85%.
    """
    try:
        from utils import similaridade as _ext

        return float(_ext(a, b))
    except (ImportError, AttributeError, TypeError, ValueError):
        pass

    if not a or not b:
        return 0.0

    from difflib import SequenceMatcher

    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio() * 100


def _igual(a: float, b: float, tol: float = TOLERANCIA_VALOR) -> bool:
    return abs((a or 0) - (b or 0)) <= tol


def _soma(valores: list[float]) -> float:
    return round(sum(valores), 2)


# ---------------------------------------------------------------------------
# COMPARAÇÃO DE CNPJ (INFORMATIVA)
# ---------------------------------------------------------------------------


def comparar_cnpjs(guia: dict, comp_cliente: dict | None) -> dict:
    """Compara o CNPJ da guia com o do comprovante do cliente.

    Esta comparação é INFORMATIVA: o resultado vai para o banco e para a
    planilha, mas não altera o status da remessa. Quem decide o status é
    o valor, a data e a NF.

    Ambos passam por normalização antes da comparação, para evitar falso
    negativo quando um vem formatado e o outro não.

    Retorna cnpj_divergente = True (diferentes), False (iguais)
    ou None (um dos dois não foi lido).
    """
    cnpj_guia = _normalizar_cnpj(guia.get("cnpj") or "")
    cnpj_comprovante = _normalizar_cnpj((comp_cliente or {}).get("cnpj_pagador") or "")

    if not cnpj_guia or not cnpj_comprovante:
        return {
            "cnpj_guia": cnpj_guia,
            "cnpj_comprovante": cnpj_comprovante,
            "cnpj_divergente": None,
            "motivo_cnpj": "CNPJ nao extraido em um dos documentos",
        }

    if cnpj_guia == cnpj_comprovante:
        return {
            "cnpj_guia": cnpj_guia,
            "cnpj_comprovante": cnpj_comprovante,
            "cnpj_divergente": False,
            "motivo_cnpj": "CNPJ confere",
        }

    return {
        "cnpj_guia": cnpj_guia,
        "cnpj_comprovante": cnpj_comprovante,
        "cnpj_divergente": True,
        "motivo_cnpj": (
            f"CNPJ divergente: guia {cnpj_guia} x comprovante {cnpj_comprovante}"
        ),
    }


# ---------------------------------------------------------------------------
# SCORE POR CRITÉRIO
# ---------------------------------------------------------------------------


def calcular_score(
    guia: dict, comp_jadlog: dict | None, comp_cliente: dict | None
) -> tuple[int, dict]:
    """Calcula score 0-100 pelos pesos do config e devolve detalhamento."""
    detalhe = {"valor": 0, "cnpj": 0, "cliente": 0, "nf": 0, "data": 0}

    vg = guia.get("valor_guia")
    vj = (comp_jadlog or {}).get("valor_pago_jadlog")
    vc = (comp_cliente or {}).get("valor_reembolso")

    # Valor: guia == pagamento Jadlog == reembolso cliente
    if vg is not None and vj is not None and _igual(vg, vj):
        detalhe["valor"] = SCORE_PESOS["valor"]
        if vc is not None and _igual(vg, vc):
            pass  # mantém pontuação cheia
        elif vc is not None:
            detalhe["valor"] = int(SCORE_PESOS["valor"] * 0.6)

    # CNPJ: guia == CNPJ do comprovante do cliente (ambos normalizados)
    # Pontua o score quando confere, mas não penaliza quando diverge:
    # o CNPJ é informativo, não é critério de validação.
    cg = _normalizar_cnpj(guia.get("cnpj") or "")
    cc = _normalizar_cnpj((comp_cliente or {}).get("cnpj_pagador") or "")
    if cg and cc and cg == cc:
        detalhe["cnpj"] = SCORE_PESOS["cnpj"]

    # Cliente: nome similar
    ng = (guia.get("cliente") or "").strip()
    nc = ((comp_cliente or {}).get("nome_pagador") or "").strip()
    if ng and nc and _similaridade(ng, nc) >= 85:
        detalhe["cliente"] = SCORE_PESOS["cliente"]

    # NF: presente na guia
    if guia.get("numero_nf"):
        detalhe["nf"] = SCORE_PESOS["nf"]

    # Data: reembolso >= pagamento Jadlog
    dj = (comp_jadlog or {}).get("data_pagamento_jadlog")
    dc = (comp_cliente or {}).get("data_reembolso")
    _dj, _dc = _dt(dj), _dt(dc)
    if _dj and _dc and _dc >= _dj:
        detalhe["data"] = SCORE_PESOS["data"]

    return sum(detalhe.values()), detalhe


# ---------------------------------------------------------------------------
# LADO JADLOG: 1 comprovante = 1 guia
# ---------------------------------------------------------------------------


def conciliar_pagamento_jadlog(guia: dict, comprovante: dict) -> dict:
    """Compara valor da guia com valor pago pela Jadlog."""
    vg = guia.get("valor_guia")
    vp = comprovante.get("valor_pago_jadlog")

    if vg is None or vp is None:
        return {
            "status": Status.REVISAO,
            "score": 0,
            "diferenca": None,
            "motivo": "Valor ausente na guia ou no comprovante",
        }

    if _igual(vg, vp):
        return {
            "status": Status.CONFERIDO,
            "score": 100,
            "diferenca": round(vp - vg, 2),
            "motivo": "Valor da guia confere com o pagamento da Jadlog",
        }

    dif = round(vp - vg, 2)
    if dif < 0:
        return {
            "status": Status.DIV_VALOR,
            "score": 60,
            "diferenca": dif,
            "motivo": f"Jadlog pagou R$ {abs(dif):.2f} a menos que a guia",
        }

    return {
        "status": Status.DIV_VALOR,
        "score": 30,
        "diferenca": dif,
        "motivo": f"Jadlog pagou R$ {dif:.2f} a mais que a guia",
    }


# ---------------------------------------------------------------------------
# LADO CLIENTE: 1 comprovante pode cobrir N reembolsos
# ---------------------------------------------------------------------------


def _combinacoes_validas(
    pendentes: list[dict], alvo: float, tol: float = TOLERANCIA_VALOR
) -> list[list[dict]]:
    """Retorna combinações de reembolsos que fecham o valor alvo.

    Programação dinâmica sobre centavos com poda: guarda apenas UMA
    combinação por soma (a primeira encontrada), o que mantém o custo
    em O(n * alvo_centavos) mesmo com 50+ pendentes. A força bruta
    anterior estourava o MAX_COMBINACOES e a versão com múltiplas
    combinações por soma travava por explosão de memória.
    """
    if alvo is None or alvo <= 0:
        return []

    alvo_cent = int(round(alvo * 100))
    tol_cent = int(round(tol * 100))
    teto = alvo_cent + tol_cent

    itens = []
    for i, r in enumerate(pendentes):
        # v3 - a coluna valor_reembolso_esperado nunca e preenchida pelo
        # pipeline, entao cai sempre em 0 e nenhuma combinacao era achada.
        # O valor esperado do reembolso e o que a Jadlog pagou de tributo
        # (ou, na falta, o valor da guia).
        v = (
            r.get("valor_reembolso_esperado")
            or r.get("valor_pago_jadlog")
            or r.get("valor_guia")
            or 0
        )
        c = int(round(float(v) * 100))
        if 0 < c <= teto:
            itens.append((i, c))

    if not itens:
        return []

    # dp[soma] = tupla de índices da PRIMEIRA combinação que atinge essa soma
    dp: dict[int, tuple[int, ...]] = {0: ()}
    for idx, valor in itens:
        for soma, combo in list(dp.items()):
            nova = soma + valor
            if nova > teto or nova in dp:
                continue
            dp[nova] = combo + (idx,)

    validas: list[list[dict]] = []
    for soma in range(max(0, alvo_cent - tol_cent), teto + 1):
        combo = dp.get(soma)
        if not combo:
            continue
        validas.append([pendentes[i] for i in combo])
        if len(validas) > MAX_COMBINACOES:
            log.warning("Limite de combinações atingido (%d)", MAX_COMBINACOES)
            break

    validas.sort(key=len)
    return validas


def _ordenar_fifo(reembolsos: list[dict]) -> list[dict]:
    """Ordena por data de pagamento Jadlog (mais antigo primeiro)."""
    return sorted(
        reembolsos,
        key=lambda r: (
            _dt(r.get("data_pagamento_jadlog")) or datetime.max,
            r.get("id") or 0,
        ),
    )


def _escolher_por_fifo(combos: list[list[dict]]) -> list[dict] | None:
    """Entre várias combinações válidas, escolhe a que quita o mais antigo primeiro."""
    if not combos:
        return None
    if len(combos) == 1:
        return combos[0]

    def chave(combo):
        ordenado = _ordenar_fifo(combo)
        return (
            ordenado[0].get("data_pagamento_jadlog") or "9999-12-31",
            len(combo),
            _soma([r.get("valor_reembolso_esperado") or 0 for r in combo]),
        )

    combos_ord = sorted(combos, key=chave)
    if chave(combos_ord[0]) == chave(combos_ord[1]):
        return None
    return combos_ord[0]


def conciliar_reembolso_cliente(pendentes: list[dict], comprovante: dict) -> dict:
    """Casa um comprovante do cliente com um ou mais reembolsos pendentes.

    Opção C (conservadora): só quita automaticamente quando existe UMA única
    interpretação possível. Qualquer ambiguidade vai para revisão manual.
    """
    valor = comprovante.get("valor_reembolso")

    if valor is None:
        return {
            "status": Status.REVISAO,
            "camada": CAMADA_MANUAL,
            "score": 0,
            "quitados": [],
            "diferenca": None,
            "motivo": "Comprovante sem valor legível",
        }

    if not pendentes:
        return {
            "status": Status.REVISAO,
            "camada": CAMADA_MANUAL,
            "score": 0,
            "quitados": [],
            "diferenca": valor,
            "motivo": "Nenhum reembolso pendente para este CNPJ",
        }

    # Calcula TODAS as combinações válidas antes de decidir.
    combos = _combinacoes_validas(pendentes, valor)

    # Nenhuma combinação: parcial ou divergente
    if not combos:
        total_pendente = _soma([_valor_item(r) for r in pendentes])
        if valor < total_pendente - TOLERANCIA_VALOR:
            return _resultado(
                Status.DIV_VALOR,
                CAMADA_MANUAL,
                50,
                [],
                valor,
                f"Pago R$ {valor:.2f} de R$ {total_pendente:.2f} pendentes",
            )
        return _resultado(
            Status.DIV_VALOR,
            CAMADA_MANUAL,
            20,
            [],
            valor,
            f"Pago R$ {valor:.2f} excede o pendente de R$ {total_pendente:.2f}",
        )

    # Múltiplas combinações: NUNCA decide sozinho (Opção C)
    if len(combos) > 1:
        return _resultado(
            Status.AGRUPADO,
            CAMADA_MANUAL,
            40,
            [],
            valor,
            f"{len(combos)} combinações válidas — revisão manual obrigatória",
        )

    # Combinação única: único caso em que quita automaticamente
    combo = combos[0]
    if len(combo) == 1:
        return _resultado(
            Status.CONFERIDO,
            CAMADA_DIRETA,
            100,
            combo,
            valor,
            "Match direto: um reembolso com valor idêntico",
        )

    return _resultado(
        Status.CONFERIDO,
        CAMADA_UNICA,
        95,
        combo,
        valor,
        f"Combinação única de {len(combo)} reembolsos",
    )


def _valor_item(item: dict) -> float:
    """Valor de reembolso de um item, com fallback quando o esperado falta.

    valor_reembolso_esperado vem da planilha do cliente. Remessa que entrou
    so pelos PDFs nao tem esse campo, e o "or 0" antigo zerava a soma: o
    valor_quitado virava 0 e a diferenca ficava igual ao valor inteiro do
    comprovante (28.47 de 28.47), escondendo que o match estava correto.

    Ordem de preferencia:
    1. valor_reembolso_esperado  - referencial do cliente, quando existe
    2. valor_reembolso_cliente   - o que o cliente devolveu de fato
    3. valor_guia                - valor original da guia

    Devolve 0.0 quando nenhum valor e utilizavel.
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


def _resultado(status, camada, score, quitados, valor, motivo) -> dict:
    soma = _soma([_valor_item(r) for r in quitados])
    return {
        "status": status,
        "camada": camada,
        "score": score,
        "quitados": quitados,
        "valor_comprovante": valor,
        "valor_quitado": soma,
        "diferenca": round((valor or 0) - soma, 2),
        "motivo": motivo,
    }


# ---------------------------------------------------------------------------
# CONCILIAÇÃO COMPLETA DE UMA REMESSA
# ---------------------------------------------------------------------------


def conciliar_remessa(
    guia: dict,
    comp_jadlog: dict | None,
    comp_cliente: dict | None,
    pendentes_cliente: list[dict] | None = None,
) -> dict:
    """Executa as duas pontas e devolve o resultado consolidado.

    O CNPJ é comparado e o resultado é devolvido em cnpj_divergente, mas
    NÃO influencia o status final. A remessa segue o fluxo normal por
    valor, data e NF, mesmo quando os CNPJs são diferentes ou um deles
    não foi lido.
    """
    resultado = {
        "numero_remessa": guia.get("numero_remessa"),
        "numero_nf": guia.get("numero_nf"),
        "lado_jadlog": None,
        "lado_cliente": None,
        "status_final": None,
        "score_final": 0,
        "detalhe_score": {},
    }

    # ------------------------------------------------------------------
    # Comparacao de CNPJ (guia x comprovante do cliente)
    # Informativa: alimenta o banco e a planilha, nao decide status.
    # ------------------------------------------------------------------
    comparacao = comparar_cnpjs(guia, comp_cliente)
    resultado.update(comparacao)

    # ------------------------------------------------------------------
    # Ponta Jadlog
    # ------------------------------------------------------------------
    if comp_jadlog:
        resultado["lado_jadlog"] = conciliar_pagamento_jadlog(guia, comp_jadlog)
    else:
        resultado["lado_jadlog"] = {
            "status": Status.AGUARDANDO,
            "score": 0,
            "diferenca": None,
            "motivo": "Comprovante da Jadlog não localizado",
        }

    # ------------------------------------------------------------------
    # Ponta cliente
    # ------------------------------------------------------------------
    if comp_cliente:
        resultado["lado_cliente"] = conciliar_reembolso_cliente(
            pendentes_cliente or [], comp_cliente
        )
    else:
        resultado["lado_cliente"] = {
            "status": Status.AGUARDANDO,
            "camada": CAMADA_AGUARDANDO,
            "score": 0,
            "quitados": [],
            "diferenca": None,
            "motivo": "Comprovante do cliente não localizado",
        }

    # ------------------------------------------------------------------
    # Score por critério (pesos do config)
    # ------------------------------------------------------------------
    score, detalhe = calcular_score(guia, comp_jadlog, comp_cliente)
    resultado["score_final"] = score
    resultado["detalhe_score"] = detalhe

    # ------------------------------------------------------------------
    # Status final
    # Decidido apenas por valor, data e NF. O CNPJ nao entra aqui.
    # ------------------------------------------------------------------
    prioridade = [
        Status.DIV_NF,
        Status.DIV_VALOR,
        Status.DIV_DATA,
        Status.AGRUPADO,
        Status.REVISAO,
        Status.AGUARDANDO,
        Status.AGRUPADO_CONF,
        Status.CONFERIDO,
    ]

    status_lados = {
        resultado["lado_jadlog"]["status"],
        resultado["lado_cliente"]["status"],
    }

    for st in prioridade:
        if st in status_lados:
            resultado["status_final"] = st
            break

    # Refina divergência de valor para NF quando aplicável
    if resultado["status_final"] == Status.DIV_VALOR:
        if detalhe["nf"] == 0 and guia.get("numero_nf"):
            resultado["status_final"] = Status.DIV_NF

    return resultado


# ---------------------------------------------------------------------------
# PONTE COM O PIPELINE: conciliar(remessa)
# ---------------------------------------------------------------------------


def _carregar_documentos(registro: dict) -> tuple[dict, dict | None, dict | None]:
    """Relê os três documentos da remessa a partir dos caminhos gravados.

    Devolve (guia, comp_jadlog, comp_cliente). Qualquer documento que não
    exista no disco volta como None, e a conciliação trata esse caso.
    """
    from pathlib import Path

    from pdf_reader import extrair_por_tipo

    def _ler(chave: str, tipo: str) -> dict | None:
        caminho = registro.get(chave)
        if not caminho:
            return None
        p = Path(caminho)
        if not p.is_file():
            log.warning("Documento ausente no disco: %s", caminho)
            return None
        try:
            dados = extrair_por_tipo(p, tipo)
        except Exception as e:
            log.error("Falha ao reler %s: %s", p.name, e)
            return None
        # Remove as chaves de diagnóstico que não são campos de negócio
        return {
            k: v for k, v in dados.items() if k not in ("texto", "_rotulos", "estados")
        }

    guia = _ler("caminho_guia", TipoDoc.GUIA) or {}
    comp_jadlog = _ler("caminho_comp_jadlog", TipoDoc.COMP_JADLOG)
    comp_cliente = _ler("caminho_comp_cliente", TipoDoc.COMP_CLIENTE)

    return guia, comp_jadlog, comp_cliente


def _buscar_pendentes(
    cnpj: str, remessa_atual: str, incluir_atual: bool = True
) -> list[dict]:
    """Busca os reembolsos pendentes do mesmo CNPJ.

    Tenta a função do database primeiro. Se ela não existir, faz a
    consulta direta. Sem esse fallback, o lado cliente nunca rodaria em
    projeto onde a função ainda não foi criada.
    """
    if not cnpj:
        return []

    try:
        import database as db

        if hasattr(db, "listar_pendentes_por_cnpj"):
            pendentes = db.listar_pendentes_por_cnpj(cnpj)
            if incluir_atual:
                return list(pendentes)
            return [
                p for p in pendentes
                if p.get("numero_remessa") != remessa_atual
            ]
    except Exception as e:
        log.warning("Falha ao buscar pendentes por CNPJ: %s", e)

    # Fallback: consulta direta
    try:
        import database as db

        with db.cursor() as cur:
            cur.execute(
                """SELECT * FROM reembolsos
                   WHERE cnpj_cliente = ? AND status = ?
                   ORDER BY data_pagamento_jadlog ASC, id ASC""",
                (cnpj, Status.AGUARDANDO),
            )
            linhas = [dict(r) for r in cur.fetchall()]
        if incluir_atual:
            return list(linhas)
        return [
            r for r in linhas if r.get("numero_remessa") != remessa_atual
        ]
    except Exception as e:
        log.error("Falha no fallback de pendentes: %s", e)
        return []


def conciliar(remessa: str) -> dict:
    """Concilia uma remessa pelo número, lendo os dados do banco e do disco.

    Esta é a função que o pipeline chama. Ela faz a ponte entre o banco e
    o motor:

      1. busca a remessa no banco;
      2. relê os três documentos da pasta original;
      3. busca os reembolsos pendentes do mesmo CNPJ;
      4. chama conciliar_remessa() com os dados montados;
      5. devolve o resultado no formato que o persistence espera.

    Devolve None quando a remessa não existe, para o pipeline seguir sem
    conciliação em vez de quebrar.
    """
    import database as db

    registro = db.buscar_por_remessa(remessa)
    if not registro:
        log.warning("Remessa %s não encontrada para conciliar", remessa)
        return None

    guia, comp_jadlog, comp_cliente = _carregar_documentos(registro)

    # A guia precisa existir: sem ela não há o que comparar
    if not guia:
        log.warning("Remessa %s sem guia legível — conciliação ignorada", remessa)
        return None

    # Garante o número da remessa no dicionário da guia
    guia.setdefault("numero_remessa", remessa)

    # Pendentes do mesmo CNPJ, para o lado cliente
    cnpj = _normalizar_cnpj(guia.get("cnpj") or registro.get("cnpj_guia") or "")
    pendentes = _buscar_pendentes(cnpj, remessa)

    resultado = conciliar_remessa(guia, comp_jadlog, comp_cliente, pendentes)

    # Completa com os dados que o persistence grava
    resultado["numero_remessa"] = remessa
    resultado.setdefault("numero_nf", guia.get("numero_nf"))

    # cnpj_divergente em 1/0/None, igual ao pipeline
    divergente = resultado.get("cnpj_divergente")
    if divergente is None:
        resultado["cnpj_divergente"] = None
    else:
        resultado["cnpj_divergente"] = 1 if divergente else 0

    log.info(
        "Conciliação de %s: %s | score %s | CNPJ %s",
        remessa,
        resultado.get("status_final"),
        resultado.get("score_final"),
        resultado.get("motivo_cnpj"),
    )

    return resultado
