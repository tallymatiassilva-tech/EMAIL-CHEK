"""Imprime _form_campos do main.py. Somente leitura."""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

linhas = Path("main.py").read_text(encoding="utf-8-sig").splitlines()
ini = next((k for k, l in enumerate(linhas)
            if l.startswith("def _form_campos")), None)
if ini is None:
    raise SystemExit("_form_campos nao encontrado no main.py")

fim = len(linhas)
for k in range(ini + 1, len(linhas)):
    if re.match(r"^def \w+\(", linhas[k]):
        fim = k
        break

print("linhas %d-%d  (%d linhas)" % (ini + 1, fim, fim - ini))
print("=" * 78)
for k in range(ini, fim):
    print("%4d | %s" % (k + 1, linhas[k]))
