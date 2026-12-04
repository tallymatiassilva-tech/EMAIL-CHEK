import csv
import logging
import re
from collections import Counter
from pathlib import Path

logging.disable(logging.CRITICAL)

import database as db

TOL = 0.02
LOTE = 1


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def guias(num):
    import pdf_reader
    from config import PASTA_ANEXOS_PADRAO, TipoDoc
    from document_classifier import classificar

    pasta = Path(PASTA_ANEXOS_PADRAO) / num
    if not pasta.is_dir():
        return []
    vistos, out = set(), []
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            if classificar(arq)[0] != TipoDoc.GUIA:
                continue
            d = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA)
        except Exception:
            continue
        v = d.get("valor_guia")
        if not v:
            continue
        assin = (
            dig(d.get("cnpj")),
            str(d.get("numero_guia") or ""),
            round(float(v), 2),
        )
        if assin in vistos:
            continue
        vistos.add(assin)
        out.append(round(float(v), 2))
    return out


with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, valor_declarado FROM lote_remessas "
        "WHERE lote_id = ? ORDER BY numero_remessa",
        (LOTE,),
    )
    rem = [dict(r) for r in cur.fetchall()]

print("lote %d | %d remessas" % (LOTE, len(rem)))
linhas = []

for r in rem:
    n = r["numero_remessa"]
    alvo = float(r["valor_declarado"] or 0)
    vs = sorted(set(guias(n)))

    if not vs:
        ver = "SEM GUIA"
    elif len(vs) == 1:
        ver = "OK" if abs(vs[0] - alvo) <= TOL else "VALOR ERRADO"
    elif any(abs(x - alvo) <= TOL for x in vs):
        ver = "CORRIGIVEL"
    else:
        ver = "SEM GUIA DO VALOR"

    txt = ",".join(f(x) for x in vs) or "-"
    linhas.append([n, f(alvo), txt, ver])
    print("  %-16s %9s  %-16s %s" % (n, f(alvo), txt, ver), flush=True)

with open("ambiguas.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["remessa", "declarado", "valores", "veredito"])
    w.writerows(linhas)

print()
for k, n in Counter(l[3] for l in linhas).most_common():
    print("  %-20s %d" % (k, n))
