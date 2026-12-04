from config import NOMES_CAMPOS
from database import get_conn

con = get_conn()
colunas = {r[1] for r in con.execute("PRAGMA table_info(reembolsos)")}
chaves = set(NOMES_CAMPOS)

print("chaves em NOMES_CAMPOS:", len(chaves))
for c in sorted(chaves):
    print(("  coluna OK   " if c in colunas else "  SEM COLUNA ") + c)

print()
print("rejeitadas por nao serem coluna:", sorted(chaves - colunas))
