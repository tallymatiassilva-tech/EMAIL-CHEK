import sqlite3
from pathlib import Path

BANCO = Path(__file__).resolve().parent / "reembolsos_v5.db"
print(f"Banco: {BANCO}")
print(f"Existe: {BANCO.is_file()}\n")

c = sqlite3.connect(BANCO)
for nome, tipo, n in c.execute("""
    SELECT a.nome_original, a.tipo_documento,
           (SELECT COUNT(*) FROM arquivo_campo ac WHERE ac.arquivo_id = a.id)
      FROM arquivo a ORDER BY a.nome_original
"""):
    print(f"{n:>3} campo(s)  {tipo:<24} {nome}")
c.close()
