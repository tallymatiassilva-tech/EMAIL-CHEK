"""Estado atual da instituicao no banco: o que existe de verdade agora.

1. Todos os .db do projeto, com tamanho e data de modificacao
2. Distribuicao COMPLETA de instituicao_comprovante, com repr
3. Cruzamento com a presenca de comprovante do cliente
4. Qualquer valor que contenha INFORM, NAO, ESCANE ou vazio
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

print("=" * 78)
print("1. BANCOS NO PROJETO")
print("=" * 78)
todos = sorted(Path(".").glob("*.db")) + sorted(Path("data").glob("*.db"))
for p in todos:
    st = p.stat()
    print("  %-42s %7.1f KB  %s" % (
        str(p), st.st_size / 1024,
        datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")))

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"
print()
print("  config.DB_PATH -> %s" % DB)
print("  existe: %s" % DB.is_file())

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

print()
print("=" * 78)
print("2. DISTRIBUICAO COMPLETA DE instituicao_comprovante")
print("=" * 78)
total = con.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]
print("  remessas no banco: %d" % total)
print()
for r in con.execute(
    "SELECT instituicao_comprovante AS v, COUNT(*) AS n "
    "FROM reembolsos GROUP BY instituicao_comprovante ORDER BY n DESC"
):
    v = r["v"]
    if v is None:
        rotulo = "NULL"
    elif str(v).strip() == "":
        rotulo = "string vazia"
    else:
        rotulo = repr(v)
        nonascii = [hex(ord(c)) for c in str(v) if ord(c) > 127]
        if nonascii:
            rotulo += "  [nao-ascii: %s]" % nonascii
    print("  %-46s %4d" % (rotulo[:46], r["n"]))

print()
print("=" * 78)
print("3. CRUZAMENTO COM O COMPROVANTE DO CLIENTE")
print("=" * 78)
q = """
SELECT
  CASE WHEN caminho_comp_cliente IS NULL
            OR TRIM(caminho_comp_cliente) = '' THEN 'sem_comprovante'
       ELSE 'com_comprovante' END AS tem_comp,
  CASE WHEN instituicao_comprovante IS NULL
            OR TRIM(instituicao_comprovante) = '' THEN 'sem_instituicao'
       ELSE 'com_instituicao' END AS tem_inst,
  COUNT(*) AS n
FROM reembolsos GROUP BY tem_comp, tem_inst ORDER BY tem_comp, tem_inst
"""
for r in con.execute(q):
    print("  %-16s %-16s %4d" % (r["tem_comp"], r["tem_inst"], r["n"]))

print()
print("=" * 78)
print("4. VALORES SUSPEITOS")
print("=" * 78)
achou = False
for padrao in ("%INFORM%", "%NAO%", "%ESCANE%", "%DESCONHEC%"):
    n = con.execute(
        "SELECT COUNT(*) FROM reembolsos "
        "WHERE instituicao_comprovante LIKE ?", (padrao,)).fetchone()[0]
    print("  LIKE %-14s %4d" % (padrao, n))
    if n:
        achou = True
        for r in con.execute(
            "SELECT DISTINCT instituicao_comprovante AS v FROM reembolsos "
            "WHERE instituicao_comprovante LIKE ? LIMIT 5", (padrao,)
        ):
            print("       %r" % r["v"])

print()
print("=" * 78)
print("5. STATUS DAS QUE TEM COMPROVANTE E NAO TEM INSTITUICAO")
print("=" * 78)
for r in con.execute("""
    SELECT status, COUNT(*) AS n FROM reembolsos
    WHERE caminho_comp_cliente IS NOT NULL
      AND TRIM(caminho_comp_cliente) <> ''
      AND (instituicao_comprovante IS NULL
           OR TRIM(instituicao_comprovante) = '')
    GROUP BY status ORDER BY n DESC
"""):
    print("  %-28s %d" % (r["status"], r["n"]))
print()
print("  (lista vazia = toda remessa com comprovante tem instituicao preenchida)")

con.close()
print()
print("fim. nada foi alterado.")
