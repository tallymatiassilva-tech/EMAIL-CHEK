"""Envelhecimento das remessas AGUARDANDO_REEMBOLSO. LE SOMENTE."""
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import config

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def data(v):
    if not v:
        return None
    s = str(v).strip()[:10]
    if "/" in s:
        try:
            d, m, a = s.split("/")
            return date(int(a), int(m), int(d))
        except (ValueError, TypeError):
            return None
    try:
        return datetime.fromisoformat(s).date()
    except (ValueError, TypeError):
        return None


def brl(v):
    try:
        return ("%.2f" % float(v)).replace(".", ",")
    except (TypeError, ValueError):
        return "-"


con = sqlite3.connect(str(config.DB_PATH))
con.row_factory = sqlite3.Row

linhas = [dict(r) for r in con.execute(
    "SELECT numero_remessa, cliente, tomador, valor_guia, "
    "valor_reembolso_esperado, data_pagamento_jadlog "
    "FROM reembolsos WHERE status = 'AGUARDANDO_REEMBOLSO'"
)]

hoje = date.today()
faixas = [("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90),
          ("91-180", 91, 180), ("181-365", 181, 365), (">365", 366, 99999)]
conta = defaultdict(int)
valor = defaultdict(float)
sem_data = 0
por_cliente = defaultdict(lambda: [0, 0.0])
por_tomador = defaultdict(lambda: [0, 0.0])

for r in linhas:
    v = r["valor_reembolso_esperado"] or r["valor_guia"] or 0
    d = data(r["data_pagamento_jadlog"])
    if d is None:
        sem_data += 1
        conta["sem data"] += 1
        valor["sem data"] += float(v)
        rotulo = "sem data"
    else:
        dias = (hoje - d).days
        for nome, de, ate in faixas:
            if de <= dias <= ate:
                conta[nome] += 1
                valor[nome] += float(v)
                rotulo = nome
                break
    por_cliente[(r["cliente"] or "-")][0] += 1
    por_cliente[(r["cliente"] or "-")][1] += float(v)
    por_tomador[(r["tomador"] or "-")][0] += 1
    por_tomador[(r["tomador"] or "-")][1] += float(v)

total = sum(float(r["valor_reembolso_esperado"] or r["valor_guia"] or 0)
            for r in linhas)

print("=" * 66)
print("AGUARDANDO_REEMBOLSO: %d remessa(s) | %s em aberto"
      % (len(linhas), brl(total)))
print("=" * 66)
print("%-10s %6s %16s" % ("idade", "qtd", "valor"))
print("-" * 66)
for nome, _, _ in faixas:
    if conta.get(nome):
        print("%-10s %6d %16s" % (nome + " d", conta[nome], brl(valor[nome])))
if conta.get("sem data"):
    print("%-10s %6d %16s" % ("sem data", conta["sem data"],
                              brl(valor["sem data"])))
print("-" * 66)
print("%-10s %6d %16s" % ("total", len(linhas), brl(total)))

print()
print("15 clientes com maior valor em aberto")
print("-" * 66)
for nome, (q, s) in sorted(por_cliente.items(), key=lambda x: -x[1][1])[:15]:
    print("  %-36s %4d  %13s" % (nome[:36], q, brl(s)))
