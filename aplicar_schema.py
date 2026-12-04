import sqlite3
from pathlib import Path

BANCO, SCHEMA = Path("reembolsos_v5.db"), Path("schema_v5.sql")
con = sqlite3.connect(BANCO)
antes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
con.executescript(SCHEMA.read_text(encoding="utf-8"))
con.commit()
depois = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
print("Criadas agora:", sorted(depois - antes))
print("Total de tabelas:", len(depois))
con.close()
