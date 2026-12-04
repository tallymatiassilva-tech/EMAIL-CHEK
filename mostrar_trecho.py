"""Imprime o corpo exato de funcoes do motor de conciliacao."""
import sys
from pathlib import Path

ALVO = sys.argv[1] if len(sys.argv) > 1 else "conciliation_engine.py"
DE = int(sys.argv[2]) if len(sys.argv) > 2 else 355
ATE = int(sys.argv[3]) if len(sys.argv) > 3 else 440

p = Path(ALVO)
if not p.is_file():
    raise SystemExit("nao achei " + ALVO)

linhas = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
print("=" * 78)
print("%s  L%d-%d" % (ALVO, DE, ATE))
print("=" * 78)
for i in range(max(0, DE - 1), min(ATE, len(linhas))):
    print("%5d | %s" % (i + 1, linhas[i]))
