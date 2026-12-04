"""Conciliacao dos pagamentos agrupados (debito em lote).

LE SOMENTE. Nao altera o banco.

USO
    python conciliar_lotes.py                 # audita e imprime
    python conciliar_lotes.py --csv lotes.csv # grava o resumo
    python conciliar_lotes.py --detalhe       # imprime uma linha por remessa

NO EXPORT
    from conciliar_lotes import criar_abas_lotes
    criar_abas_lotes(wb)      # antes do wb.save()
"""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# Campo de reembolsos comparado com lotes.comprovante_valor.
# Troque para "valor_pago_jadlog" ou "valor_reembolso_cliente" se a
# conciliacao correta for outra.
CAMPO_CONCILIACAO = "valor_guia"
TOLERANCIA = 0.01

CORES = {
    "CONCILIADO": "C6EFCE",
    "DIFERENCA": "FFEB9C",
    "INCOMPLETO": "FFCC99",
    "SEM COMPROVANTE": "FFC7CE",
    "SEM VALOR DEBITADO": "E7E6E6",
    "SEM REMESSA": "E7E6E6",
    "DUPLICADO": "FF9999",
}


def _f(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _soma(itens, campo):
    vals = [_f(x.get(campo)) for x in itens]
    if any(v is None for v in vals):
        return None
    return round(sum(vals), 2)


def carregar():
    with db.cursor() as c:
        c.execute(
            "SELECT l.id AS lote, l.arquivo, l.comprovante_caminho, "
            "       l.comprovante_valor, l.valor_declarado AS declarado_lote, "
            "       l.qtd_remessas, l.grupos, "
            "       lr.numero_remessa, lr.valor_declarado AS declarado_rateio, "
            "       lr.grupo, "
            "       r.valor_guia, r.valor_pago_jadlog, r.valor_reembolso_cliente, "
            "       r.status, r.tomador, r.cliente "
            "FROM lotes l "
            "LEFT JOIN lote_remessas lr ON lr.lote_id = l.id "
            "LEFT JOIN reembolsos r ON r.numero_remessa = lr.numero_remessa "
            "ORDER BY l.id, lr.numero_remessa"
        )
        return [dict(x) for x in c.fetchall()]


def resumo_lotes(linhas, campo=CAMPO_CONCILIACAO):
    """Uma linha por lote, com a checagem de conciliacao."""
    por_lote = defaultdict(list)
    for x in linhas:
        por_lote[x["lote"]].append(x)

    em_lotes = defaultdict(set)
    for x in linhas:
        if x["numero_remessa"]:
            em_lotes[x["numero_remessa"]].add(x["lote"])

    saida = []
    for lote, itens in sorted(por_lote.items()):
        rem = [x for x in itens if x["numero_remessa"]]
        debito = _f(itens[0]["comprovante_valor"])
        soma = _soma(rem, campo)
        soma_rateio = _soma(rem, "declarado_rateio")
        declarado_lote = _f(itens[0]["declarado_lote"])
        qtd_lote = itens[0]["qtd_remessas"]

        dup = [r for r in rem if len(em_lotes[r["numero_remessa"]]) > 1]
        falta = [r for r in rem if _f(r.get(campo)) is None]

        if not rem:
            status = "SEM REMESSA"
        elif not itens[0]["comprovante_caminho"]:
            status = "SEM COMPROVANTE"
        elif debito is None:
            status = "SEM VALOR DEBITADO"
        elif dup:
            status = "DUPLICADO"
        elif falta:
            status = "INCOMPLETO"
        elif abs(soma - debito) <= TOLERANCIA:
            status = "CONCILIADO"
        else:
            status = "DIFERENCA"

        dif = None if (debito is None or soma is None) else round(soma - debito, 2)
        dif_rateio = (
            None
            if (declarado_lote is None or soma_rateio is None)
            else round(soma_rateio - declarado_lote, 2)
        )

        comp = itens[0]["comprovante_caminho"] or ""
        saida.append(
            {
                "lote": lote,
                "comprovante": Path(comp).name if comp else "",
                "existe": bool(comp) and Path(comp).is_file(),
                "debito": debito,
                "qtd_lote": qtd_lote,
                "qtd_real": len(rem),
                "soma": soma,
                "declarado_lote": declarado_lote,
                "soma_rateio": soma_rateio,
                "dif_rateio": dif_rateio,
                "diferenca": dif,
                "status": status,
                "duplicadas": ", ".join(sorted({r["numero_remessa"] for r in dup})),
                "remessas": ", ".join(str(x["numero_remessa"]) for x in rem),
            }
        )
    return saida


def detalhe(linhas):
    """Uma linha por remessa, com o pagamento a que pertence."""
    em_lotes = defaultdict(set)
    for x in linhas:
        if x["numero_remessa"]:
            em_lotes[x["numero_remessa"]].add(x["lote"])

    saida = []
    for x in linhas:
        if not x["numero_remessa"]:
            continue
        dup = len(em_lotes[x["numero_remessa"]]) > 1
        guia = _f(x.get(CAMPO_CONCILIACAO))
        saida.append(
            {
                "lote": x["lote"],
                "remessa": x["numero_remessa"],
                "tomador": x["tomador"] or "",
                "rateio": _f(x["declarado_rateio"]),
                "declarado": _f(x["valor_declarado"])
                if "valor_declarado" in x
                else None,
                "guia": guia,
                "pago_jadlog": _f(x["valor_pago_jadlog"]),
                "reembolso_cliente": _f(x["valor_reembolso_cliente"]),
                "status_remessa": x["status"] or "",
                "dup": "SIM" if dup else "",
            }
        )
    return saida


def sem_lote():
    with db.cursor() as c:
        c.execute(
            "SELECT r.numero_remessa, r.tomador, r.valor_guia "
            "FROM reembolsos r "
            "LEFT JOIN lote_remessas lr ON lr.numero_remessa = r.numero_remessa "
            "WHERE lr.numero_remessa IS NULL "
            "ORDER BY r.numero_remessa"
        )
        return [dict(x) for x in c.fetchall()]


def _brl(v):
    return "-" if v is None else ("%.2f" % v).replace(".", ",")


def imprimir(res):
    print(
        "%-6s %-11s %4s %12s %12s %11s  %s"
        % ("lote", "debito", "qtd", "soma guia", "dif", "rateio dif", "status")
    )
    print("-" * 78)
    for r in res:
        print(
            "%-6s %-11s %3d/%d %12s %12s %11s  %s"
            % (
                r["lote"],
                _brl(r["debito"]),
                r["qtd_real"],
                r["qtd_lote"] or 0,
                _brl(r["soma"]),
                _brl(r["diferenca"]),
                _brl(r["dif_rateio"]),
                r["status"],
            )
        )
    print("-" * 78)
    for r in res:
        if r["status"] != "CONCILIADO":
            print(
                "  lote %s: %s%s"
                % (
                    r["lote"],
                    r["status"],
                    " | duplicadas: " + r["duplicadas"] if r["duplicadas"] else "",
                )
            )
        if r["existe"] is False:
            print(
                "  lote %s: comprovante nao esta no disco (%s)"
                % (r["lote"], r["comprovante"])
            )
        if r["dif_rateio"] not in (None, 0.0):
            print(
                "  lote %s: rateio nao fecha com lotes.valor_declarado (%s)"
                % (r["lote"], _brl(r["dif_rateio"]))
            )


def criar_abas_lotes(wb, campo=CAMPO_CONCILIACAO):
    """Acrescenta as abas 'Lotes' e 'Lotes Detalhe' ao workbook."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    linhas = carregar()
    res = resumo_lotes(linhas, campo)
    det = detalhe(linhas)

    negrito = Font(bold=True, color="FFFFFF")
    fundo = PatternFill("solid", fgColor="44546A")

    def montar(nome, cols, dados, larguras):
        if nome in wb.sheetnames:
            del wb[nome]
        ws = wb.create_sheet(nome)
        ws.append(cols)
        for c in ws[1]:
            c.font = negrito
            c.fill = fundo
            c.alignment = Alignment(horizontal="center", vertical="center")
        for d in dados:
            ws.append([d.get(k) for k in cols])
        for i, w in enumerate(larguras, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        return ws

    cols_r = [
        "lote",
        "comprovante",
        "existe",
        "debito",
        "qtd_lote",
        "qtd_real",
        "soma",
        "declarado_lote",
        "soma_rateio",
        "dif_rateio",
        "diferenca",
        "status",
        "duplicadas",
        "remessas",
    ]
    ws = montar(
        "Lotes", cols_r, res, [7, 30, 8, 12, 9, 9, 12, 14, 13, 12, 11, 20, 22, 60]
    )

    for i, r in enumerate(res, start=2):
        cor = CORES.get(r["status"])
        if cor:
            ws.cell(row=i, column=12).fill = PatternFill("solid", fgColor=cor)
        for col in (4, 7, 8, 9, 10, 11):
            ws.cell(row=i, column=col).number_format = "#,##0.00"
        ws.cell(row=i, column=14).alignment = Alignment(wrap_text=True, vertical="top")

    cols_d = [
        "lote",
        "remessa",
        "tomador",
        "rateio",
        "guia",
        "pago_jadlog",
        "reembolso_cliente",
        "status_remessa",
        "dup",
    ]
    wsd = montar("Lotes Detalhe", cols_d, det, [7, 18, 34, 12, 12, 13, 16, 16, 6])
    for r in range(2, wsd.max_row + 1):
        for col in (4, 5, 6, 7):
            wsd.cell(row=r, column=col).number_format = "#,##0.00"
        if wsd.cell(row=r, column=9).value == "SIM":
            wsd.cell(row=r, column=2).fill = PatternFill("solid", fgColor="FF9999")

    return len(res), len(det)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--detalhe", action="store_true")
    ap.add_argument("--campo", default=CAMPO_CONCILIACAO)
    a = ap.parse_args()

    linhas = carregar()
    res = resumo_lotes(linhas, a.campo)
    imprimir(res)

    orfas = sem_lote()
    print("\nremessas fora de qualquer lote: %d" % len(orfas))
    for o in orfas[:20]:
        print(
            "  %s  %-32s %s"
            % (
                o["numero_remessa"],
                (o["tomador"] or "")[:32],
                _brl(_f(o["valor_guia"])),
            )
        )

    if a.detalhe:
        print()
        print(
            "%-6s %-18s %-30s %10s %10s"
            % ("lote", "remessa", "tomador", "rateio", "guia")
        )
        for d in detalhe(linhas):
            print(
                "%-6s %-18s %-30s %10s %10s %s"
                % (
                    d["lote"],
                    d["remessa"],
                    d["tomador"][:30],
                    _brl(d["rateio"]),
                    _brl(d["guia"]),
                    d["dup"],
                )
            )

    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, delimiter=";", fieldnames=list(res[0].keys()))
            w.writeheader()
            w.writerows(res)
        print("\ncsv: %s" % a.csv)


if __name__ == "__main__":
    main()
