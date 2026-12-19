"""Qual data o aging usa: a real do documento ou a de importacao?

1. Campos de data que existem e quantos estao preenchidos
2. O que o calculo de dias_reembolso usa no export_excel
3. O que aging_aguardando / aging_real usam
4. Se data_importacao aparece em algum calculo de idade
"""
import re
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
total = con.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]

print("=" * 78)
print("1. CAMPOS DE DATA E PREENCHIMENTO")
print("=" * 78)
print("  total: %d remessas" % total)
for campo in ("data_emissao", "data_vencimento", "data_pagamento_jadlog",
              "data_reembolso_cliente", "data_importacao", "data_atualizacao"):
    n = con.execute(
        "SELECT COUNT(*) FROM reembolsos "
        "WHERE %s IS NOT NULL AND TRIM(%s) <> ''" % (campo, campo)
    ).fetchone()[0]
    print("  %-26s %4d  (%.0f%%)" % (campo, n, n / total * 100))

print()
print("  distribuicao por mes de cada data real:")
for campo in ("data_vencimento", "data_pagamento_jadlog"):
    print()
    print("  %s:" % campo)
    for r in con.execute(
        "SELECT substr(%s,1,7) AS mes, COUNT(*) AS n FROM reembolsos "
        "WHERE %s IS NOT NULL AND TRIM(%s) <> '' "
        "GROUP BY mes ORDER BY mes" % (campo, campo, campo)
    ):
        print("    %-10s %4d" % (r["mes"], r["n"]))

print()
print("  diametro real do acervo:")
for campo in ("data_vencimento", "data_pagamento_jadlog", "data_importacao"):
    r = con.execute(
        "SELECT MIN(%s) AS a, MAX(%s) AS b FROM reembolsos "
        "WHERE %s IS NOT NULL AND TRIM(%s) <> ''" % (campo, campo, campo, campo)
    ).fetchone()
    if r["a"]:
        print("    %-24s %s ate %s" % (campo, str(r["a"])[:10], str(r["b"])[:10]))
con.close()

print()
print("=" * 78)
print("2. O QUE CADA ARQUIVO USA PARA CALCULAR IDADE")
print("=" * 78)
alvos = [
    "export_excel.py", "aging_aguardando.py", "aging_real.py",
    "aging_sem_documento.py", "dashboard.py", "persistence.py",
]
for nome in alvos:
    p = Path(nome)
    if not p.is_file():
        print("  %-26s (nao existe)" % nome)
        continue
    try:
        txt = p.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError as e:
        print("  %-26s ilegivel (%s)" % (nome, e))
        continue
    print()
    print("  %s" % nome)
    achou = False
    for campo in ("data_importacao", "data_vencimento", "data_pagamento_jadlog",
                  "data_reembolso_cliente"):
        n = txt.count(campo)
        if n:
            achou = True
            print("      %-26s %d ocorrencia(s)" % (campo, n))
    for m in re.finditer(r"def\s+(\w*(?:dias|aging|idade|aging)\w*)", txt, re.I):
        print("      funcao: %s" % m.group(1))
    if not achou:
        print("      nenhuma data usada diretamente")

print()
print("=" * 78)
print("3. VEREDITO")
print("=" * 78)
print("  data_importacao e a data da CARGA, nao do documento.")
print("  Se o aging usar data_vencimento ou data_pagamento_jadlog, a")
print("  informacao de idade esta correta e nao ha nada a corrigir.")
print("  Se usar data_importacao, todas as remessas parecem ter a mesma")
print("  idade — problema pre-existente da carga, nao do reprocessamento.")
print()
print("fim. nada foi alterado.")
