from pathlib import Path
import ast

ARQ = Path("dashboard.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if 'dias_reembolso") is not None' in src:
    raise SystemExit("ABORTADO: correcao ja aplicada.")

A = '    dias = [r["dias_reembolso"] for r in registros if r.get("dias_reembolso")]'
N = ('    # "is not None": zero e um valor legitimo (reembolso no mesmo dia).\n'
     '    # Com "if r.get(...)" o zero era descartado e ficava fora da media.\n'
     '    dias = [r["dias_reembolso"] for r in registros\n'
     '            if r.get("dias_reembolso") is not None]')

n = src.count(A)
if n != 1:
    raise SystemExit("ABORTADO: ancora encontrada %dx em dashboard.py." % n)

novo = src.replace(A, N)
ast.parse(novo)

bak = Path("dashboard_antes_dias.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("media agora inclui zero. Backup:", bak.name)
