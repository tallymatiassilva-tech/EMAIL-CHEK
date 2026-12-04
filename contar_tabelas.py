import sqlite3
from pathlib import Path
import config

con = sqlite3.connect(Path(config.DB_PATH))
con.row_factory = sqlite3.Row
cur = con.cursor()

nomes = [r[0] for r in cur.execute(
    "SELECT name FROM sqlite_master WHERE type='table' "
    "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]

print("=== LINHAS POR TABELA ===")
for nome in nomes:
    n = cur.execute('SELECT COUNT(*) FROM "%s"' % nome).fetchone()[0]
    print("  %-24s %d" % (nome, n))

print("\n=== reembolsos: conteudo ===")
linhas = cur.execute("""
    SELECT numero_remessa, cliente, valor_guia, valor_reembolso_cliente,
           autenticacao_cliente, autenticacao_jadlog, nosso_numero_jadlog, status
    FROM reembolsos ORDER BY numero_remessa LIMIT 10""").fetchall()
if not linhas:
    print("  (vazia)")
for r in linhas:
    print(" ", dict(r))
con.close()
