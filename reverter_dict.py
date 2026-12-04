from pathlib import Path
import ast

ARQ = Path("dashboard.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

N = ('    # dict(): db.listar() pode devolver sqlite3.Row, que nao tem .get().\n'
     '    # O bloco do tempo medio le com r.get("dias_reembolso").\n'
     '    registros = [dict(r) for r in db.listar()]')
A = "    registros = db.listar()"

if N not in src:
    raise SystemExit("ABORTADO: texto do patch nao encontrado.")

novo = src.replace(N, A)
ast.parse(novo)

bak = Path("dashboard_antes_reverter.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("revertido. Backup:", bak.name)
