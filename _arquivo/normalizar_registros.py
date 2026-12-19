from pathlib import Path
import ast

ARQ = Path("dashboard.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "[dict(r) for r in db.listar()]" in src:
    raise SystemExit("ABORTADO: normalizacao ja aplicada.")

A = "    registros = db.listar()"
N = ("    # dict(): db.listar() pode devolver sqlite3.Row, que nao tem .get().\n"
     "    # O bloco do tempo medio le com r.get(\"dias_reembolso\").\n"
     "    registros = [dict(r) for r in db.listar()]")

n = src.count(A)
if n != 1:
    raise SystemExit("ABORTADO: ancora encontrada %dx em dashboard.py." % n)

novo = src.replace(A, N)
ast.parse(novo)

bak = Path("dashboard_antes_dict.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("registros convertidos para dict. Backup:", bak.name)
