from pathlib import Path
import ast

ARQ = Path("pipeline.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if 'registro["uf"]' in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

A = '        registro["tributo"] = c.get("tributo")\n'
N = A + '        registro["uf"] = c.get("uf")\n'

n = src.count(A)
if n != 1:
    raise SystemExit("ABORTADO: ancora encontrada %dx em pipeline.py." % n)

novo = src.replace(A, N)
ast.parse(novo)

bak = Path("pipeline_antes_uf.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("registro['uf'] inserido no bloco da guia. Backup:", bak.name)
