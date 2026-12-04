import sqlite3
from pathlib import Path

db = Path(r"data\reembolsos.db")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()

tabelas = [r[0] for r in cur.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
)]

for t in tabelas:
    n = cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    print(f"\n=== {t} ({n} linha(s))")
    for c in cur.execute(f'PRAGMA table_info("{t}")'):
        print(f"    {c['name']:30} {c['type']}")
    if n:
        print("    --- amostra:")
        for row in cur.execute(f'SELECT * FROM "{t}" LIMIT 1'):
            for k in row.keys():
                v = row[k]
                if isinstance(v, str) and len(v) > 100:
                    v = v[:100] + "..."
                print(f"      {k} = {v!r}")
