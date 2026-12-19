"""A instituicao do reembolso chega ate a planilha?

1. Colunas da tabela reembolsos (procura instituicao/banco)
2. Valores preenchidos e a distribuicao real
3. Onde "institui" aparece nos modulos do nucleo
4. Se export_excel.py referencia instituicao ou ignora
"""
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

NUCLEO = [
    "config.py", "database.py", "persistence.py", "pipeline.py",
    "export_excel.py", "pdf_reader.py", "document_classifier.py",
    "conciliation_engine.py", "app.py", "tela_revisar.py",
    "migrar_instituicao.py", "instituicao_detect.py",
]

print("=" * 78)
print("1. COLUNAS DA TABELA reembolsos")
print("=" * 78)
if not DB.is_file():
    raise SystemExit("banco nao encontrado: %s" % DB)
print("  banco: %s (%.1f KB)" % (DB, DB.stat().st_size / 1024))

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
cols = [r[1] for r in con.execute("PRAGMA table_info(reembolsos)")]
print("  total de colunas: %d" % len(cols))

alvo = [c for c in cols if "institui" in c.lower() or "banco" in c.lower()]
if alvo:
    print("  colunas de instituicao/banco: %s" % ", ".join(alvo))
else:
    print("  NENHUMA coluna de instituicao na tabela.")

print()
print("  todas as colunas:")
for i in range(0, len(cols), 3):
    print("    " + "  ".join("%-24s" % c for c in cols[i:i + 3]))

print()
print("=" * 78)
print("2. A COLUNA ESTA PREENCHIDA?")
print("=" * 78)
total = con.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]
print("  remessas no banco: %d" % total)
if not alvo:
    print("  nada a medir: a coluna nao existe.")
for c in alvo:
    vazios = con.execute(
        "SELECT COUNT(*) FROM reembolsos "
        "WHERE %s IS NULL OR TRIM(CAST(%s AS TEXT)) = ''" % (c, c)
    ).fetchone()[0]
    print()
    print("  %s: %d de %d preenchidos | %d vazios"
          % (c, total - vazios, total, vazios))
    for row in con.execute(
        "SELECT %s AS v, COUNT(*) AS n FROM reembolsos "
        "GROUP BY %s ORDER BY n DESC LIMIT 15" % (c, c)
    ):
        print("      %-34s %d" % (str(row["v"])[:34], row["n"]))
con.close()

print()
print("=" * 78)
print("3. ONDE 'institui' APARECE NO NUCLEO")
print("=" * 78)
for nome in NUCLEO:
    p = Path(nome)
    if not p.is_file():
        print("  %-26s (nao existe nesta pasta)" % nome)
        continue
    try:
        linhas = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    except OSError as e:
        print("  %-26s ilegivel: %s" % (nome, e))
        continue
    achados = [(n, l.strip()) for n, l in enumerate(linhas, 1)
               if "institui" in l.lower()]
    if not achados:
        print("  %-26s nenhuma mencao" % nome)
        continue
    print("  %-26s %d linha(s)" % (nome, len(achados)))
    for n, l in achados[:25]:
        print("      %4d | %s" % (n, l[:90]))

print()
print("=" * 78)
print("4. VEREDITO")
print("=" * 78)
sinopse = []
exp = Path("export_excel.py")
if exp.is_file():
    txt = exp.read_text(encoding="utf-8-sig", errors="ignore")
    sinopse.append(("export_excel menciona instituicao", "institui" in txt.lower()))
    sinopse.append(("export_excel menciona banco", "banco" in txt.lower()))
    sinopse.append(("export_excel menciona cliente", "cliente" in txt.lower()))
for rotulo, ok in sinopse:
    print("  %-38s %s" % (rotulo, "SIM" if ok else "NAO"))

print()
print("  Leitura: se o banco tem coluna de instituicao preenchida mas o")
print("  export_excel.py nao menciona 'institui', a planilha recebe o dado")
print("  so por posicao de coluna — e qualquer mudanca de ordem quebra.")
print("fim. nada foi alterado.")
