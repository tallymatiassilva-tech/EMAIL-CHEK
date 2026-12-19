import sqlite3
from pathlib import Path
import config

db = Path(config.DB_PATH)
print("=== BANCO DO APP ===")
print("DB_PATH:", db, "| existe:", db.is_file())
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()

print("\n=== TABELAS ===")
for (nome,) in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"):
    n = cur.execute('SELECT COUNT(*) FROM "%s"' % nome).fetchone()[0]
    print("  %-24s %d linha(s)" % (nome, n))

cols = [r[1] for r in cur.execute('PRAGMA table_info("reembolsos")')]
print("\n=== COLUNAS DE reembolsos ===")
print("  " + (", ".join(cols) if cols else "(tabela nao existe)"))

print("\n=== EXCEL x BANCO ===")
try:
    import export_excel as ex
    pedidas = [c[0] for c in ex.COLUNAS]
    faltando = [c for c in pedidas if cols and c not in cols]
    print("  colunas no Excel:", len(pedidas))
    print("  que o banco NAO tem:", faltando or "nenhuma")
except Exception as e:
    print("  erro ao importar export_excel:", e)

print("\n=== CAMPOS NOVOS ===")
for c in ("autenticacao_cliente", "id_transacao_cliente",
          "autenticacao_jadlog", "nosso_numero_jadlog"):
    print("  %-22s %s" % (c, "existe" if c in cols else "FALTA"))

con.close()
