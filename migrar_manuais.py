import sqlite3, pathlib, config

con = sqlite3.connect(pathlib.Path(config.DB_PATH))
tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if "reembolsos" not in tabelas:
    raise SystemExit("ABORTADO: tabela reembolsos nao existe.")

colunas = {r[1] for r in con.execute("PRAGMA table_info(reembolsos)")}
if "campos_manuais" in colunas:
    print("coluna campos_manuais ja existe — nada a fazer.")
else:
    con.execute("ALTER TABLE reembolsos ADD COLUMN campos_manuais TEXT")
    con.commit()
    print("coluna campos_manuais criada.")

print("colunas:", len(colunas) + ("campos_manuais" not in colunas))
