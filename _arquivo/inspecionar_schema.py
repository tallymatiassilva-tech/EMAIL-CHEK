"""Inspecao do banco antes de criar a coluna instituicao.

LE SOMENTE. Nao altera schema, nao grava, nao move arquivo.

POR QUE ESTE PASSO EXISTE
    Vou gravar instituicao_comprovante e layout_comprovante em
    reembolsos. Se upsert_reembolso() montar o INSERT com uma lista fixa
    de colunas, a coluna nova seria IGNORADA em silencio - sem erro, sem
    aviso, e a planilha sairia vazia. Preciso ver como o INSERT e feito
    e quais colunas existem hoje.
"""
import inspect
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

print("=" * 78)
print("1. COLUNAS ATUAIS DE reembolsos")
print("=" * 78)

with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    cols = c.fetchall()

for c_ in cols:
    print("  %-28s %-10s" % (c_["name"], c_["type"]))

nomes = [c_["name"] for c_ in cols]
print()
print("  total de colunas: %d" % len(nomes))
for alvo in ("instituicao_comprovante", "layout_comprovante"):
    print("  %-28s %s" % (alvo, "JA EXISTE" if alvo in nomes else "falta criar"))

print()
print("=" * 78)
print("2. COMO O upsert_reembolso MONTA O INSERT")
print("=" * 78)

try:
    fonte = inspect.getsource(db.upsert_reembolso)
except Exception as e:
    fonte = ""
    print("  nao foi possivel ler a fonte: %s" % e)

if fonte:
    print(fonte)

print()
print("=" * 78)
print("3. VEREDITO")
print("=" * 78)

# Detecta lista fixa de colunas
fixa = bool(re.search(r"colunas\s*=\s*[\[\(]", fonte))
generico = bool(re.search(r"registro\.keys\(\)|for\s+k\s+in\s+registro", fonte))

if generico:
    print("  o INSERT usa as chaves do dicionario. Coluna nova entra sozinha,")
    print("  basta existir no schema. Nao precisa mexer no upsert.")
elif fixa:
    print("  ATENCAO: o INSERT usa lista FIXA de colunas. A coluna nova")
    print("  precisa ser acrescentada nessa lista, senao e ignorada em silencio.")
else:
    print("  nao consegui classificar automaticamente. Veja a fonte acima.")

print()
print("4. AMOSTRA DE 2 REGISTROS")
print("=" * 78)
with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, caminho_comp_cliente FROM reembolsos "
        "WHERE caminho_comp_cliente IS NOT NULL AND caminho_comp_cliente <> '' "
        "LIMIT 2"
    )
    for r in c.fetchall():
        print("  %s" % r["numero_remessa"])
        print("    comp: %s" % Path(r["caminho_comp_cliente"]).name)

print()
print("fim. nada foi alterado.")
