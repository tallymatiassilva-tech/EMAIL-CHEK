"""O que falta para o patch de autenticacao e ID da transacao.

1. Estado atual das 4 colunas no banco (quantas preenchidas).
2. Linhas do pipeline.py que citam esses campos e colunas.
3. Fonte de _buscar_autenticacao e _buscar_nome_pagador.

Somente leitura.
"""
import inspect
import re
from pathlib import Path

import database as db
import pdf_reader

COLUNAS = ("autenticacao_cliente", "id_transacao_cliente",
           "autenticacao_jadlog", "nosso_numero_jadlog")

print("=" * 78)
print("1. ESTADO ATUAL DAS COLUNAS")
print("=" * 78)
with db.cursor() as cur:
    cur.execute("SELECT COUNT(*) AS n FROM reembolsos")
    total = cur.fetchone()["n"]
    print("  remessas na base:", total)
    print()
    for col in COLUNAS:
        cur.execute(
            "SELECT COUNT(*) AS n FROM reembolsos "
            "WHERE {} IS NOT NULL AND TRIM({}) <> ''".format(col, col)
        )
        n = cur.fetchone()["n"]
        print("  %-24s preenchidas %4d / %d" % (col, n, total))

print()
print("=" * 78)
print("2. MAPEAMENTO NO pipeline.py")
print("=" * 78)
alvo = Path("pipeline.py")
padrao = re.compile(r"autentic|transac|nosso_numero|nome_pagador", re.I)
achou = False
if alvo.is_file():
    for i, linha in enumerate(
        alvo.read_text(encoding="utf-8-sig", errors="ignore").splitlines(), 1
    ):
        b = linha.rstrip()
        if b.strip().startswith("#") or not padrao.search(b):
            continue
        achou = True
        print("  L%-5d %s" % (i, b.strip()[:92]))
if not achou:
    print("  nenhuma linha encontrada")

print()
print("=" * 78)
print("3. FUNCOES DE BUSCA DO pdf_reader")
print("=" * 78)
for nome in ("_buscar_autenticacao", "_buscar_nome_pagador",
             "_extrair_comprovante_cliente"):
    fn = getattr(pdf_reader, nome, None)
    print("-" * 78)
    print(nome)
    print("-" * 78)
    if fn is None:
        print("  NAO EXISTE")
    else:
        try:
            print(inspect.getsource(fn))
        except Exception as e:
            print("  sem fonte:", e)
    print()
