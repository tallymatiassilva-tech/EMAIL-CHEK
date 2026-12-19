"""Move _tela_baixas para antes de ROTAS.

CAUSA DO NameError
  O patch anterior inseriu a funcao logo antes de def main(), na linha
  1038. Mas ROTAS esta na 1028 e referencia _tela_baixas. Python executa
  o modulo de cima para baixo, entao o nome ainda nao existia.

O QUE FAZ
  Remove o bloco "# >>> tela baixas" de onde esta e insere antes da
  primeira constante do modulo (TELAS). Nenhuma outra linha e alterada.
  TELAS e ROTAS ficam como estao, com a entrada "5. Baixas".

IDEMPOTENTE
  Se a funcao ja estiver antes de ROTAS, nao faz nada.

USO
  python mover_baixas.py            # mostra antes e depois
  python mover_baixas.py --aplicar  # grava, com backup
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
MARCA = "# >>> tela baixas"

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

idx_marca = next((k for k, l in enumerate(linhas) if l.strip() == MARCA), None)
if idx_marca is None:
    sys.exit("marcador %r nao encontrado. Rode antes ligar_baixas.py" % MARCA)

idx_rotas = next((k for k, l in enumerate(linhas)
                  if re.match(r"^ROTAS\s*=", l)), None)
idx_telas = next((k for k, l in enumerate(linhas)
                  if re.match(r"^TELAS\s*=", l)), None)
if idx_rotas is None:
    sys.exit("ROTAS nao encontrado")
if idx_telas is None:
    sys.exit("TELAS nao encontrado")

print("=" * 74)
print("ANTES")
print("=" * 74)
print("  TELAS na linha %d" % (idx_telas + 1))
print("  ROTAS na linha %d" % (idx_rotas + 1))
print("  _tela_baixas na linha %d" % (idx_marca + 1))

if idx_marca < idx_rotas:
    print()
    print("ja esta na ordem correta. Nada a fazer.")
    raise SystemExit(0)

# ---------------------------------------------------------------- bloco
# vai da marca ate a linha antes do proximo def de nivel zero
fim = len(linhas)
for k in range(idx_marca + 1, len(linhas)):
    if re.match(r"^(def |class |[A-Z_][A-Z_0-9]{2,}\s*=)", linhas[k]):
        fim = k
        break

bloco = linhas[idx_marca:fim]
while bloco and not bloco[-1].strip():
    bloco.pop()

print()
print("bloco a mover: %d linhas" % len(bloco))
for l in bloco:
    print("  | %s" % l[:86])

restantes = linhas[:idx_marca] + linhas[fim:]

# remove brancos extras deixados no lugar
if idx_marca > 0 and idx_marca < len(restantes):
    while (idx_marca < len(restantes)
           and not restantes[idx_marca].strip()
           and idx_marca > 0
           and not restantes[idx_marca - 1].strip()):
        restantes.pop(idx_marca)

# ---------------------------------------------------------------- insercao
novo_telas = next((k for k, l in enumerate(restantes)
                   if re.match(r"^TELAS\s*=", l)), None)
if novo_telas is None:
    sys.exit("perdi TELAS ao remover o bloco. Nada gravado.")

restantes[novo_telas:novo_telas] = bloco + ["", ""]

# remove brancos triplos que o movimento possa ter criado
limpo = []
for i, l in enumerate(restantes):
    if not l.strip() and limpo and not limpo[-1].strip():
        if len(limpo) >= 2 and not limpo[-2].strip():
            continue
    limpo.append(l)
restantes = limpo

novo = "\n".join(restantes) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("DEPOIS")
print("=" * 74)
for k, l in enumerate(restantes):
    if MARCA in l or re.match(r"^TELAS\s*=", l) or re.match(r"^ROTAS\s*=", l):
        print("%4d | %s" % (k + 1, l[:88]))

print()
print("  linhas: %d -> %d" % (len(linhas), len(restantes)))

# checagem semantica: a funcao tem que vir antes de ROTAS
pos_marca = next((k for k, l in enumerate(restantes) if MARCA in l), None)
pos_rotas = next((k for k, l in enumerate(restantes)
                  if re.match(r"^ROTAS\s*=", l)), None)
if pos_marca is None or pos_rotas is None:
    sys.exit("NAO GRAVADO: marcador ou ROTAS sumiram")
if pos_marca > pos_rotas:
    sys.exit("NAO GRAVADO: a funcao continuaria depois de ROTAS")
print("  ordem   : _tela_baixas (%d) antes de ROTAS (%d) — ok"
      % (pos_marca + 1, pos_rotas + 1))

try:
    compile(novo, "main.py", "exec")
    print("  sintaxe : ok")
except SyntaxError as e:
    print("  sintaxe : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python mover_baixas.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_ordem_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
