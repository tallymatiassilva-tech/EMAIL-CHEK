"""Exportacao dos reembolsos para Excel, com coluna unica por campo.

O QUE MUDOU NESTA VERSÃO (v2)
1. CNPJ É SOMENTE LEITURA
A aba Divergencias não inclui mais remessa por causa de CNPJ diferente.
Antes o filtro era "status crítico OU cnpj_divergente = 1", e uma remessa
com CNPJ diferente da guia e do comprovante entrava na aba como se fosse
problema. Não é: o CNPJ é informativo.

Agora a aba Divergencias filtra apenas por status crítico. O CNPJ
continua aparecendo na aba Reembolsos, nas colunas CNPJ Guia, CNPJ
Comprovante e CNPJ Divergente — só não classifica a remessa como
divergente.

2. COLUNA UNICA POR CAMPO
Cada campo continua com UMA coluna só. Quando o valor existe, a celula
mostra o valor. Quando nao existe, a celula mostra o motivo — e fica
pintada para achar rapido.

    Valor Guia          CNPJ Comprovante
    R$ 21,28            12.345.678/0001-90
    NAO LIDO            NAO LIDO
    R$ 21,28            BAIXA CONFIANCA

3. DE ONDE VEM O MOTIVO
O pipeline grava o estado de cada campo em campos_estado, como JSON:
    {"guia.pdf": {"valor_guia": "ok", "cnpj": "nao_lido"}, ...}
O export achata esse mapa num dicionario unico por remessa e consulta o
estado do campo quando o valor esta vazio.

4. REGRA DE CONFLITO ENTRE DOCUMENTOS
O mesmo campo pode aparecer em mais de um documento com estados
diferentes. O estado mais grave vence, nesta ordem:
    nao_lido  >  baixa_confianca  >  ok

CORES
    NAO LIDO          vermelho claro (FFC7CE)
    BAIXA CONFIANCA   amarelo claro (FFEB9C)
    CNPJ Divergente SIM  vermelho forte (FF9999) — só destaca, não filtra
    Status INCOMPLETA amarelo (FFEB9C)
"""

import json
from datetime import datetime
from pathlib import Path

import database as db
import persistence as ps
from config import (
    CAMPO_BAIXA,
    CAMPO_NAO_LIDO,
    CAMPO_OK,
    PASTA_EXPORTACAO,
    Status,
)
from log_manager import get_logger

log = get_logger("export")

# Status que entram na aba Divergencias.
# CNPJ NÃO está aqui: ele é somente leitura.
STATUS_CRITICOS = {
    Status.DIV_VALOR,
    Status.DIV_NF,
    Status.DIV_DATA,
    Status.REVISAO,
    Status.AGRUPADO,
}

# Texto que aparece na celula quando o valor nao foi lido.
TEXTO_NAO_LIDO = "NAO LIDO"
TEXTO_BAIXA = "BAIXA CONFIANCA"

# Gravidade dos estados, para resolver conflito entre documentos.
# Quanto maior, mais grave. O mais grave vence.
GRAVIDADE_ESTADO = {
    CAMPO_OK: 0,
    CAMPO_BAIXA: 1,
    CAMPO_NAO_LIDO: 2,
}

COLUNAS = [
    ("numero_remessa", "Remessa", 16),
    ("numero_nf", "NF", 12),
    ("tomador", "Tomador", 38),
    ("cnpj_guia", "CNPJ Guia", 20),
    ("cnpj_comprovante", "CNPJ Comprovante", 20),
    ("cnpj_divergente", "CNPJ Divergente", 16),
    ("numero_guia", "Guia", 18),
    ("cliente", "Cliente", 32),
    ("cnpj_cliente", "CNPJ", 20),
    ("uf", "UF", 6),
    ("tributo", "Tributo", 12),
    ("valor_guia", "Valor Guia", 14),
    ("data_emissao", "Emissao", 12),
    ("data_vencimento", "Vencimento", 12),
    ("valor_pago_jadlog", "Pago Jadlog", 14),
    ("data_pagamento_jadlog", "Data Pgto Jadlog", 16),
    ("valor_reembolso_cliente", "Reembolso Cliente", 18),
    ("data_reembolso_cliente", "Data Reembolso", 15),
    ("instituicao_comprovante", "Instituicao", 20),
    ("layout_comprovante", "Layout", 14),
    ("dias_reembolso", "Dias", 8),
    ("status", "Status", 24),
    ("score", "Score", 8),
    ("formato_guia", "Formato Guia", 12),
    ("motivo_incompleta", "Motivo Incompleta", 60),
    ("data_atualizacao", "Atualizado em", 20),
    ("autenticacao_cliente", "Autenticação Cliente", 26),
    ("id_transacao_cliente", "ID Transação Cliente", 32),
    ("autenticacao_jadlog", "Autenticação Jadlog", 22),
    ("nosso_numero_jadlog", "Nosso Número Jadlog", 34),
    ("pagamento", "PAGAMENTO", 16),
    ('baixa_em', 'Baixa em', 12),
    ('baixa_protocolo', 'Protocolo Baixa', 18),
    ('baixa_obs', 'Observacao Baixa', 30),
]

# Colunas que contem data (recebem number_format dd/mm/yyyy)
COLUNAS_DATA = {
    "data_emissao",
    "data_vencimento",
    "data_pagamento_jadlog",
    "data_reembolso_cliente",
    "data_atualizacao",
}

# Campos que recebem a marcacao de estado quando vazios.
# v3 - so os campos obrigatorios de algum tipo geram marca de ausencia.
# Antes a lista tinha 16 campos e uma remessa INCOMPLETA acendia 16
# celulas vermelhas, acusando falta de UF, Tributo, Cliente e Tomador
# mesmo quando o documento nao tem esses campos. Campo nao obrigatorio
# agora fica vazio e honesto.
CAMPOS_MARCAVEIS = {
    "valor_guia",
    "data_vencimento",
    "valor_pago_jadlog",
    "data_pagamento_jadlog",
    "valor_reembolso_cliente",
    "data_reembolso_cliente",
}

# Nomes de estado gravados pelo pipeline que nao batem com o nome da
# coluna no Excel. Sem este mapa, "cnpj_guia" nunca encontra o estado
# "cnpj" e a celula fica vazia em vez de NAO LIDO.
ALIAS_ESTADO = {
    "cnpj_guia": "cnpj",
    "cnpj_cliente": "cnpj",
    "cnpj_comprovante": "cnpj_pagador",
}

MAPA_DIVERGENCIA = {
    True: "SIM",
    False: "NAO",
    1: "SIM",
    0: "NAO",
    "True": "SIM",
    "False": "NAO",
    None: "NAO LIDO",
    "": "NAO LIDO",
}


# ---------------------------------------------------------------------------
# ESTADOS DOS CAMPOS
# ---------------------------------------------------------------------------


def _estados_do_registro(registro: dict) -> dict:
    """Achata o campos_estado num mapa unico campo -> estado.

    O pipeline grava o estado por arquivo:
        {"guia.pdf": {"valor_guia": "ok"}, "comp.pdf": {"valor_guia": "nao_lido"}}

    Aqui os mapas sao fundidos num so, e o estado mais grave vence.
    Sem essa regra, um documento lido sobrescreveria o outro e a planilha
    esconderia a falha.
    """
    bruto = registro.get("campos_estado")
    if not bruto:
        return {}

    try:
        por_arquivo = json.loads(bruto)
    except (json.JSONDecodeError, TypeError):
        return {}

    if not isinstance(por_arquivo, dict):
        return {}

    estados = {}
    for mapa in por_arquivo.values():
        if not isinstance(mapa, dict):
            continue
        for campo, estado in mapa.items():
            atual = estados.get(campo)
            if atual is None:
                estados[campo] = estado
                continue
            # O mais grave vence
            if GRAVIDADE_ESTADO.get(estado, 0) > GRAVIDADE_ESTADO.get(atual, 0):
                estados[campo] = estado

    return estados


def _motivo_ausencia(
    registro: dict, campo: str, estados: dict | None = None
) -> str:
    """Devolve o texto que explica por que o campo esta vazio.

    v3 - recebe o mapa de estados ja calculado, para nao refazer o
    json.loads a cada celula. E consulta o nome alternativo do campo,
    porque o pipeline grava "cnpj" e a coluna se chama "cnpj_guia".
    """
    if estados is None:
        estados = _estados_do_registro(registro)
    estado = estados.get(campo)
    if estado is None and campo in ALIAS_ESTADO:
        estado = estados.get(ALIAS_ESTADO[campo])

    if estado == CAMPO_BAIXA:
        return TEXTO_BAIXA
    if estado == CAMPO_NAO_LIDO:
        return TEXTO_NAO_LIDO

    # Sem estado registrado: o campo simplesmente nao existe no documento.
    # Se a remessa esta incompleta, aponta; se nao, deixa vazio mesmo.
    if registro.get("status") == Status.INCOMPLETA:
        return TEXTO_NAO_LIDO

    return ""


# ---------------------------------------------------------------------------
# CONVERSAO DE VALORES
# ---------------------------------------------------------------------------


def _parse_data(valor) -> datetime | None:
    """Converte uma data em datetime para o Excel.

    Aceita:
    - dd/mm/yyyy (formato do pdf_reader)
    - YYYY-MM-DD (formato ISO)
    - datetime (ja convertido)
    """
    if valor is None or valor == "":
        return None

    if isinstance(valor, datetime):
        return valor

    s = str(valor).strip()[:10]

    # dd/mm/yyyy
    if "/" in s:
        try:
            d, m, a = s.split("/")
            return datetime(int(a), int(m), int(d))
        except (ValueError, TypeError):
            return None

    # YYYY-MM-DD
    try:
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def _dias_entre(inicio, fim) -> int | None:
    """Dias corridos entre duas datas. None quando falta uma."""
    d1 = _parse_data(inicio)
    d2 = _parse_data(fim)
    if d1 is None or d2 is None:
        return None
    return (d2 - d1).days


def _valor_celula(
    registro: dict, campo: str, estados: dict | None = None
):
    """Valor do campo, ou o motivo de estar vazio.

    Uma coluna so por campo. Quando o valor existe, mostra o valor.
    Quando nao existe, mostra NAO LIDO ou BAIXA CONFIANCA — e a celula
    e pintada em _escrever_dados.
    """
    valor = registro.get(campo)

    # Indicador de divergencia de CNPJ tem tratamento proprio.
    # É informativo: mostra SIM/NAO/NAO LIDO, mas não classifica a remessa.
    if campo == "cnpj_divergente":
        if valor is None or valor == "":
            return "NAO LIDO"
        return MAPA_DIVERGENCIA.get(valor, "NAO LIDO")

    # Campo vazio: aponta o motivo
    if valor is None or valor == "":
        if campo == "dias_reembolso":
            # Derivado: dias entre pagamento e reembolso.
            # A coluna existe no banco mas o pipeline nunca a preenche.
            return _dias_entre(
                registro.get("data_pagamento_jadlog"),
                registro.get("data_reembolso_cliente"),
            )
        if campo in CAMPOS_MARCAVEIS:
            return _motivo_ausencia(registro, campo, estados)
        return ""

    # Campo com valor: devolve o valor convertido
    if campo in COLUNAS_DATA:
        return _parse_data(valor)

    return valor


def _linhas_para_excel(registros: list[dict]) -> list[list]:
    """Linhas da planilha. Calcula os estados uma vez por remessa."""
    linhas = []
    for registro in registros:
        estados = _estados_do_registro(registro)
        linhas.append(
            [
                _valor_celula(registro, campo, estados)
                for campo, _, _ in COLUNAS
            ]
        )
    return linhas


# ---------------------------------------------------------------------------
# ESCRITA NO EXCEL
# ---------------------------------------------------------------------------


def _escrever_cabecalho(ws, cor: str):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    for col_idx, (_, titulo, largura) in enumerate(COLUNAS, 1):
        cell = ws.cell(row=1, column=col_idx, value=titulo)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=cor)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col_idx)].width = largura


def _escrever_dados(ws, registros: list[dict]):
    from openpyxl.styles import Alignment, PatternFill

    vermelho = PatternFill("solid", fgColor="FFC7CE")
    amarelo = PatternFill("solid", fgColor="FFEB9C")
    vermelho_forte = PatternFill("solid", fgColor="FF9999")
    verde = PatternFill("solid", fgColor="C6EFCE")

    for row_idx, linha in enumerate(_linhas_para_excel(registros), 2):
        for col_idx, valor in enumerate(linha, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=valor)
            campo = COLUNAS[col_idx - 1][0]

            # Marca de ausencia: pinta e centraliza
            if valor == TEXTO_NAO_LIDO:
                cell.fill = vermelho
                cell.alignment = Alignment(horizontal="center")
                continue

            if valor == TEXTO_BAIXA:
                cell.fill = amarelo
                cell.alignment = Alignment(horizontal="center")
                continue

            # Valor presente: formata conforme o tipo
            if campo.startswith("valor_"):
                cell.number_format = "R$ #,##0.00"
            elif campo in COLUNAS_DATA:
                cell.number_format = "dd/mm/yyyy"
                cell.alignment = Alignment(horizontal="center")
            elif campo == "score":
                cell.alignment = Alignment(horizontal="center")
            elif campo == "cnpj_divergente":
                # Só destaca visualmente. Não filtra nada.
                cell.alignment = Alignment(horizontal="center")
                if valor == "SIM":
                    cell.fill = vermelho_forte
            elif campo == "pagamento":
                cell.alignment = Alignment(horizontal="center")
                if str(valor).startswith("LOTE"):
                    cell.fill = verde
                elif valor == "AGUARDANDO":
                    cell.fill = amarelo
                elif valor == "SEM PAGAMENTO":
                    cell.fill = vermelho
            elif campo == "status":
                if valor == Status.INCOMPLETA:
                    cell.fill = amarelo


def _e_divergente_cnpj(registro: dict) -> bool:
    """Remessa com CNPJ divergente entre guia e comprovante.

    Usado apenas para o contador do Resumo. NÃO entra no filtro da aba
    Divergencias, porque CNPJ é somente leitura.
    """
    return registro.get("cnpj_divergente") in (True, 1, "True")


# ---------------------------------------------------------------------------
# EXPORTACAO
# ---------------------------------------------------------------------------


def _mapa_pagamento() -> dict:
    """Numero de remessa -> rotulo de pagamento.

    LOTE n          a remessa esta em lote_remessas
    INDIVIDUAL      tem comprovante da Jadlog proprio
    AGUARDANDO      sem comprovante, esperando o reembolso do cliente
    SEM PAGAMENTO   sem lote e sem comprovante: falta leitura
    """
    mapa = {}
    try:
        with db.cursor() as cur:
            cur.execute("SELECT numero_remessa, lote_id FROM lote_remessas")
            for linha in cur.fetchall():
                r = dict(linha)
                mapa[str(r["numero_remessa"])] = "LOTE %s" % r["lote_id"]

            cur.execute(
                "SELECT numero_remessa, caminho_comp_jadlog, status "
                "FROM reembolsos"
            )
            for linha in cur.fetchall():
                r = dict(linha)
                chave = str(r["numero_remessa"])
                if chave in mapa:
                    continue
                if (r.get("caminho_comp_jadlog") or "").strip():
                    mapa[chave] = "INDIVIDUAL"
                elif str(r.get("status") or "").startswith("AGUARDANDO"):
                    mapa[chave] = "AGUARDANDO"
                else:
                    mapa[chave] = "SEM PAGAMENTO"
    except Exception as e:
        log.warning("Falha ao montar mapa de pagamento: %s", e)
    return mapa


def exportar(caminho_destino: str | Path | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    if caminho_destino is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        caminho_destino = PASTA_EXPORTACAO / f"reembolsos_{stamp}.xlsx"

    caminho_destino = Path(caminho_destino)
    caminho_destino.parent.mkdir(parents=True, exist_ok=True)

    registros = db.listar()

    # v4 - rotulo de pagamento: LOTE n, INDIVIDUAL, AGUARDANDO
    # ou SEM PAGAMENTO. Vem do banco, em uma consulta so.
    _pag = _mapa_pagamento()
    for _r in registros:
        _r["pagamento"] = _pag.get(
            str(_r.get("numero_remessa")), "SEM PAGAMENTO"
        )
    if not registros:
        # v3 - antes retornava um caminho que nao existia e a tela dizia
        # "planilha gerada". Agora o arquivo e salvo vazio, com cabecalho.
        log.warning("Nenhum reembolso no banco para exportar")
        _wb_vazio = Workbook()
        _ws = _wb_vazio.active
        _ws.title = "Reembolsos"
        _escrever_cabecalho(_ws, "1F4E78")
        _wb_vazio.save(caminho_destino)
        return caminho_destino

    wb = Workbook()

    # ABA 1: REEMBOLSOS
    ws = wb.active
    ws.title = "Reembolsos"
    _escrever_cabecalho(ws, "1F4E78")
    _escrever_dados(ws, registros)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    # ABA 2: DIVERGENCIAS
    # Filtra APENAS por status crítico. O CNPJ não entra aqui: ele é
    # somente leitura e aparece como coluna na aba Reembolsos.
    criticos = [r for r in registros if r.get("status") in STATUS_CRITICOS]
    ws2 = wb.create_sheet("Divergencias")
    _escrever_cabecalho(ws2, "C00000")
    _escrever_dados(ws2, criticos)
    ws2.freeze_panes = "A2"
    ws2.auto_filter.ref = ws2.dimensions

    # ABA 3: INCOMPLETAS
    # Remessas com campo obrigatorio nao lido. As celulas apontam o que
    # faltou, e o motivo completo fica na coluna Motivo Incompleta.
    incompletas = [r for r in registros if r.get("status") == Status.INCOMPLETA]
    ws3 = wb.create_sheet("Incompletas")
    _escrever_cabecalho(ws3, "BF8F00")
    _escrever_dados(ws3, incompletas)
    ws3.freeze_panes = "A2"
    ws3.auto_filter.ref = ws3.dimensions

    # ABA 4: RESUMO
    ws4 = wb.create_sheet("Resumo")

    ws4["A1"] = "RESUMO DA CONCILIACAO"
    ws4["A1"].font = Font(bold=True, size=14)
    ws4.merge_cells("A1:C1")

    ws4["A3"] = "Total de reembolsos"
    ws4["B3"] = len(registros)

    div_cnpj = len([r for r in registros if _e_divergente_cnpj(r)])
    nao_lido = len(
        [
            r
            for r in registros
            if r.get("cnpj_divergente") is None or r.get("cnpj_divergente") == ""
        ]
    )
    ws4["A4"] = "CNPJ divergente (informativo)"
    ws4["B4"] = div_cnpj
    ws4["A5"] = "CNPJ nao lido (informativo)"
    ws4["B5"] = nao_lido
    ws4["A6"] = "Remessas incompletas"
    ws4["B6"] = len(incompletas)
    ws4["A7"] = "Remessas em divergencia"
    ws4["B7"] = len(criticos)

    ws4["A9"] = "Por status"
    ws4["A9"].font = Font(bold=True)
    # v3 - o resumo nao pode derrubar a exportacao. Antes, qualquer falha
    # em persistence abortava antes do wb.save() e nenhum arquivo saia.
    row = 10
    try:
        por_status = ps.estatisticas_por_status()
    except Exception as e:
        log.warning("Falha em estatisticas_por_status: %s", e)
        por_status = {}
    for status, qtd in sorted(por_status.items(), key=lambda x: -x[1]):
        ws4.cell(row=row, column=1, value=status)
        ws4.cell(row=row, column=2, value=qtd)
        row += 1

    row += 1
    ws4.cell(row=row, column=1, value="Por camada").font = Font(bold=True)
    row += 1
    try:
        por_camada = ps.estatisticas_por_camada()
    except Exception as e:
        log.warning("Falha em estatisticas_por_camada: %s", e)
        por_camada = {}
    for camada, qtd in sorted(por_camada.items(), key=lambda x: -x[1]):
        ws4.cell(row=row, column=1, value=camada)
        ws4.cell(row=row, column=2, value=qtd)
        row += 1

    ws4.column_dimensions["A"].width = 34
    ws4.column_dimensions["B"].width = 12

    # v4 - abas Lotes e Lotes Detalhe. Se o modulo nao existir, a
    # exportacao continua: so as abas nao sao criadas.
    try:
        from conciliar_lotes import criar_abas_lotes
        criar_abas_lotes(wb)
    except Exception as e:
        log.warning("Abas de lote nao geradas: %s", e)

    wb.save(caminho_destino)
    log.info("Exportado: %s (%d registros)", caminho_destino, len(registros))
    return caminho_destino
