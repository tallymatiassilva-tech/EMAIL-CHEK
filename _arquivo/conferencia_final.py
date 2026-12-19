"""Conferencia final pos-aplicacao.

LE SOMENTE. Confere que a migracao e o patch produziram o esperado.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

ok = 0
falhas = []

print("=" * 78)
print("1. COLUNAS")
print("=" * 78)
with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    cols = {r["name"] for r in c.fetchall()}
for alvo in ("instituicao_comprovante", "layout_comprovante"):
    existe = alvo in cols
    ok += 1 if existe else 0
    print("  %-28s %s" % (alvo, "OK" if existe else "FALTA"))
    if not existe:
        falhas.append(alvo)
print("  total de colunas: %d" % len(cols))

print()
print("=" * 78)
print("2. DISTRIBUICAO GRAVADA")
print("=" * 78)
with db.cursor() as c:
    c.execute(
        "SELECT instituicao_comprovante AS i, COUNT(*) AS n FROM reembolsos "
        "WHERE instituicao_comprovante IS NOT NULL "
        "GROUP BY i ORDER BY n DESC"
    )
    dist = [(r["i"], r["n"]) for r in c.fetchall()]

ESPERADO = {"SANTANDER": 77, "BANCO_DO_BRASIL": 77, "ITAU": 17,
            "MERCADO_PAGO": 4, "INTER": 4, "CAIXA": 3, "SICREDI": 3,
            "BRADESCO": 1, "VIACREDI": 1,
            "NAO INFORMADO - ESCANEADO": 44, "FATURA DA JADLOG": 3}
obtido = dict(dist)
for k, v in ESPERADO.items():
    n = obtido.get(k, 0)
    bateu = n == v
    ok += 1 if bateu else 0
    print("  %-28s esperado %3d   gravado %3d   %s"
          % (k, v, n, "OK" if bateu else "DIFERENTE"))
    if not bateu:
        falhas.append(k)

print()
print("=" * 78)
print("3. LAYOUT GRAVADO")
print("=" * 78)
with db.cursor() as c:
    c.execute(
        "SELECT layout_comprovante AS l, COUNT(*) AS n FROM reembolsos "
        "WHERE layout_comprovante IS NOT NULL GROUP BY l ORDER BY n DESC"
    )
    for r in c.fetchall():
        print("  %-24s %4d" % (r["l"], r["n"]))

print()
print("=" * 78)
print("4. PIPELINE E EXPORT")
print("=" * 78)
for arquivo, marca in (("pipeline.py", "def _instituicao_e_layout("),
                       ("export_excel.py", '"instituicao_comprovante", "Instituicao"')):
    p = Path(arquivo)
    tem = p.is_file() and marca in p.read_text(encoding="utf-8-sig", errors="ignore")
    ok += 1 if tem else 0
    print("  %-18s %-32s %s" % (arquivo, marca[:32], "OK" if tem else "FALTA"))
    if not tem:
        falhas.append(arquivo)

print()
print("=" * 78)
print("VEREDITO: %s" % ("TUDO CERTO" if not falhas else "PENDENCIAS: " + ", ".join(falhas)))
print("=" * 78)
print("fim. nada foi alterado.")
