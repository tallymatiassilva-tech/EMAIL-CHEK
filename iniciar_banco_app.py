import ast
import sqlite3
from pathlib import Path

from config import DB_PATH
import database

p = Path(DB_PATH)
print("DB_PATH :", p.resolve())
print("existe  :", p.is_file(), "| bytes:", p.stat().st_size if p.is_file() else "-")


def tabelas():
    con = sqlite3.connect(p)
    nomes = sorted(r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"))
    con.close()
    return nomes


print("tabelas antes:", tabelas() or "(nenhuma)")

tree = ast.parse(Path("database.py").read_text(encoding="utf-8"))
funcs = [(n.name, n.lineno) for n in tree.body if isinstance(n, ast.FunctionDef)]
print("\nfuncoes candidatas em database.py:")
for nome, ln in funcs:
    if any(k in nome for k in ("inici", "init", "criar", "garantir", "migrar")):
        print(f"  linha {ln}: {nome}")

alvo = None
for nome in ("inicializar", "iniciar_banco", "init_db", "setup_banco",
             "criar_tabelas", "garantir_tabelas", "inicializar_banco"):
    if callable(getattr(database, nome, None)):
        alvo = nome
        break

if alvo:
    print(f"\nchamando database.{alvo}()")
    getattr(database, alvo)()
else:
    print("\nNENHUMA funcao de init conhecida. Me manda a lista acima.")

depois = tabelas()
print("\ntabelas depois:", depois or "(nenhuma)")
print("layout_treinado existe:", "layout_treinado" in depois)
