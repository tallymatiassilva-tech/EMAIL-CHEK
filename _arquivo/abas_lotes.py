@'
"""Abas de conciliacao de pagamento agrupado + coluna PAGAMENTO.

Usa carregar/resumo_lotes/detalhe de conciliar_lotes.py e acrescenta ao
workbook:
  - aba "Lotes"          uma linha por debito, com o status da conciliacao
  - aba "Lotes Detalhe"  uma linha por remessa, com o lote a que pertence
  - coluna PAGAMENTO     na aba principal: LOTE n / INDIVIDUAL /
                         SEM PAGAMENTO / AGUARDANDO

USO no export_excel.py, logo antes de wb.save(...):

    from abas_lotes import aplicar
    aplicar(wb)

Rodar direto mostra o que seria gravado, sem tocar em arquivo:

    python abas_lotes.py
"""
import re
import sys

from conciliar_lotes import carregar, resumo_lotes, detalhe
import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ABAS = ("Lotes", "Lotes Detalhe")

CORES = {
    "CONCILIADO": "C6EFCE",
    "DIFERENCA": "FFEB9C",
    "INCOMPLETO": "FFCC99",
    "SEM COMPROVANTE": "FFC7CE",
    "SEM VALOR DEBITADO": "E7E6E6",
    "SEM REMESSA": "E7E6E6",
    "DUPLICADO": "FF9999",
}

COR_PAG = {
    "LOTE": "C6EFCE",
    "INDIVIDUAL": "E7E6E6",
    "SEM PAGAMENTO": "FFC7CE",
    "AGUARDANDO": "FFEB9C",
}

NUM = "#,##0.00"


def _pinta(cel, cor):
    from openpyxl.styles import PatternFill
    if cor:
        cel.fill = PatternFill("solid", fgColor=cor)


def _cabecalho(ws, cols, larguras):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="44546A")
        c.alignment = Alignment(horizontal="center", vertical="center")
    for i, w in enumerate(larguras, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def _asha_coluna_remessa(ws, max_lin=12):
    """Acha a coluna de numero de remessa pelo cabecalho."""
    for r in range(1, min(ws.max_row, max_lin) + 1):
        for c in range(1, ws.max_column + 1):
            v = ws.cell(row=r, column=c).value
            if not isinstance(v, str):
                continue
            u = v.upper().strip()
            if "REMESSA" in u and not u.endswith("REMESSAS"):
                return r, c
    return None, None


def _mapas():
    with db.cursor() as c:
        c.execute("SELECT numero_remessa, lote_id FROM lote_remessas")
        lote = {str(x["numero_remessa"]): x["lote_id"] for x in c.fetchall()}
        c.execute("SELECT numero_remessa, caminho_comp_jadlog, status "
                  "FROM reembolsos")
        resto = {str(x["numero_remessa"]):
                 ((x["caminho_comp_jadlog"] or "").strip(), x["status"] or "")
                 for x in c.fetchall()}
    return lote, resto


def marcar_pagamento(ws, lote, resto):
    """Acrescenta a coluna PAGAMENTO. Devolve o resumo da contagem."""
    hr, col = _asha_coluna_remessa(ws)
    if not col:
        return None

    nova = ws.max_column + 1
    h = ws.cell(row=hr, column=nova, value="PAGAMENTO")
    from openpyxl.styles import Alignment, Font, PatternFill
    h.font = Font(bold=True, color="FFFFFF")
    h.fill = PatternFill("solid", fgColor="44546A")
    h.alignment = Alignment(horizontal="center", vertical="center")

    cont = {"lote": 0, "individual": 0, "sem": 0, "aguardando": 0, "vazio": 0}

    for r in range(hr + 1, ws.max_row + 1):
        v = ws.cell(row=r, column=col).value
        if v is None or str(v).strip() == "":
            cont["vazio"] += 1
            continue
        chave = str(v).strip()
        cel = ws.cell(row=r, column=nova)

        if chave in lote:
            cel.value = "LOTE %s" % lote[chave]
            _pinta(cel, COR_PAG["LOTE"])
            cont["lote"] += 1
            continue

        comp, status = resto.get(chave, ("", ""))
        if comp:
            cel.value = "INDIVIDUAL"
            _pinta(cel, COR_PAG["INDIVIDUAL"])
            cont["individual"] += 1
        elif status == "AGUARDANDO_REEMBOLSO":
            cel.value = "AGUARDANDO"
            _pinta(cel, COR_PAG["AGUARDANDO"])
            cont["aguardando"] += 1
        else:
            cel.value = "SEM PAGAMENTO"
            _pinta(cel, COR_PAG["SEM PAGAMENTO"])
            cont["sem"] += 1

    from openpyxl.utils import get_column_letter
    ws.column_dimensions[get_column_letter(nova)].width = 16
    return cont


def criar_abas(wb, campo="valor_guia"):
    linhas = carregar()
    res = resumo_lotes(linhas, campo)
    det = detalhe(linhas)

    for nome in ABAS:
        if nome in wb.sheetnames:
            del wb[nome]

    cols = ["lote", "comprovante", "existe", "debito", "qtd_lote", "qtd_real",
            "soma", "declarado_lote", "soma_rateio", "dif_rateio",
            "diferenca", "status", "duplicadas", "remessas"]
    ws = wb.create_sheet("Lotes")
    _cabecalho(ws, cols, [7, 30, 8, 12, 9, 9, 12, 14, 13, 12, 11, 20, 22, 60])
    for x in res:
        ws.append([x.get(k) for k in cols])
    for i, x in enumerate(res, start=2):
        _pinta(ws.cell(row=i, column=12), CORES.get(x["status"]))
        for c in (4, 7, 8, 9, 10, 11):
            ws.cell(row=i, column=c).number_format = NUM
    ws.auto_filter.ref = ws.dimensions

    cols = ["lote", "remessa", "tomador", "rateio", "guia", "pago_jadlog",
            "reembolso_cliente", "status_remessa", "dup"]
    wsd = wb.create_sheet("Lotes Detalhe")
    _cabecalho(wsd, cols, [7, 18, 34, 12, 12, 13, 16, 16, 6])
    for x in det:
        wsd.append([x.get(k) for k in cols])
    for i, x in enumerate(det, start=2):
        for c in (4, 5, 6, 7):
            wsd.cell(row=i, column=c).number_format = NUM
        if x["dup"] == "SIM":
            _pinta(wsd.cell(row=i, column=2), "FF9999")
    wsd.auto_filter.ref = wsd.dimensions

    return len(res), len(det)


def aplicar(wb, campo="valor_guia"):
    """Cria as duas abas e marca a coluna PAGAMENTO na aba principal."""
    n_lotes, n_rem = criar_abas(wb, campo)

    lote, resto = _mapas()
    alvo = None
    for ws in wb.worksheets:
        if ws.title in ABAS:
            continue
        if _asha_coluna_remessa(ws)[1]:
            alvo = ws
            break

    if alvo is None:
        print("  aviso: aba principal nao encontrada (cabecalho REMESSA)")
        return n_lotes, n_rem, None

    cont = marcar_pagamento(alvo, lote, resto)
    print("  aba %-12s PAGAMENTO: %d lote, %d individual, "
          "%d aguardando, %d sem pagamento"
          % (alvo.title, cont["lote"], cont["individual"],
             cont["aguardando"], cont["sem"]))
    print("  abas novas: Lotes (%d linha) e Lotes Detalhe (%d linha)"
          % (n_lotes, n_rem))
    return n_lotes, n_rem, cont


if __name__ == "__main__":
    linhas = carregar()
    res = resumo_lotes(linhas)
    print("%-6s %-11s %6s %12s %12s  %s"
          % ("lote", "debito", "qtd", "soma guia", "dif", "status"))
    for x in res:
        print("%-6s %-11s %3d/%-3d %12s %12s  %s"
              % (x["lote"], x["debito"], x["qtd_real"], x["qtd_lote"] or 0,
                 x["soma"], x["diferenca"], x["status"]))

    lote, resto = _mapas()
    import collections
    c = collections.Counter()
    for k, (comp, status) in resto.items():
        if k in lote:
            c["lote"] += 1
        elif comp:
            c["individual"] += 1
        elif status == "AGUARDANDO_REEMBOLSO":
            c["aguardando"] += 1
        else:
            c["sem pagamento"] += 1
    print()
    for k, v in c.items():
        print("  %-14s %d" % (k, v))
    print("\nnada foi gravado. Para aplicar: from abas_lotes import aplicar")
'@ | Set-Content -Path abas_lotes.py -Encoding utf8