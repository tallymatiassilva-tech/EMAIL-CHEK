"""Aumenta a coluna dos documentos de [1, 1] para [1, 1.4].

O QUE FAZ
  Troca apenas a proporcao das duas colunas criadas por lado_a_lado.py.
  Com [1, 1.4] a coluna dos documentos fica com ~58% da largura e a dos
  campos com ~42%. Nada mais em _detalhe e alterado.

ABORTA SEM GRAVAR SE
  - _col_campos nao existir (o layout lado a lado nao foi aplicado)
  - houver mais de uma linha st.columns com _col_campos
  - a linha nao tiver [1, 1] no formato esperado
  - a sintaxe nao compilar

IDEMPOTENTE
  Se ja estiver em [1, 1.4], nao faz nada.

USO
  python coluna_maior.py            # mostra
  python coluna_maior.py --aplicar  # grava, com backup
"""
import ast
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

print("=" * 74)
print("1. ESTADO ATUAL")
print("=" * 74)

if "_col_campos" not in orig:
    print("  _col_campos: AUSENTE")
    print()
    print("  O layout lado a lado ainda nao foi aplicado.")
    print("  Rode primeiro:")
    print("    python lado_a_lado.py")
    print("    python lado_a_lado.py --aplicar")
    raise SystemExit(0)

print("  _col_campos: presente")

alvos = [k for k, l in enumerate(linhas)
         if "_col_campos" in l and "st.columns" in l]
if len(alvos) != 1:
    print("  linhas com st.columns e _col_campos: %s" % (alvos or "nenhuma"))
    sys.exit("NAO GRAVADO: esperava 1 linha, achei %d" % len(alvos))

k = alvos[0]
print("  linha %d: %s" % (k + 1, linhas[k].strip()))

if "1.4" in linhas[k]:
    print()
    print("  ja esta em [1, 1.4]. Nada a fazer.")
    raise SystemExit(0)

if "[1, 1]" not in linhas[k]:
    print()
    print("  NAO GRAVADO: a linha nao tem [1, 1] no formato esperado.")
    raise SystemExit(0)

# ---------------------------------------------------------------- troca
novas = list(linhas)
novas[k] = linhas[k].replace("[1, 1]", "[1, 1.4]")
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("2. DEPOIS")
print("=" * 74)
print("%4d | %s" % (k + 1, novas[k].strip()))
print()
print("  antes : %s" % linhas[k].strip())
print("  depois: %s" % novas[k].strip())

# ---------------------------------------------------------------- validacao
print()
print("=" * 74)
print("3. VALIDACAO")
print("=" * 74)
try:
    a2 = ast.parse(novo)
    print("  sintaxe            : ok")
except SyntaxError as e:
    print("  sintaxe            : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

proporcao = None
for n in ast.walk(a2):
    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
        if getattr(n.value.func, "attr", "") == "columns" and n.value.args:
            primeiro = n.value.args[0]
            if isinstance(primeiro, ast.List) and len(primeiro.elts) == 2:
                try:
                    vals = [ast.literal_eval(e) for e in primeiro.elts]
                except Exception:
                    continue
                if vals[1] == 1.4:
                    proporcao = (vals, n.lineno)
                    break

if proporcao is None:
    raise SystemExit("NAO GRAVADO: [1, 1.4] nao encontrado no AST")

print("  proporcao          : %s (linha %d)" % (proporcao[0], proporcao[1]))
print("  coluna documentos  : ~58%% da largura")
print("  coluna campos      : ~42%% da largura")

d2 = next((n for n in a2.body
           if isinstance(n, ast.FunctionDef) and n.name == "_detalhe"), None)
if d2 is None:
    raise SystemExit("NAO GRAVADO: _detalhe desapareceu")

seg = ast.get_source_segment(novo, d2) or ""
for rot, cond in (
    ("_form_campos na esquerda", "_col_campos" in seg),
    ("documentos na direita", "_col_docs" in seg),
    ("controle_baixa intacto", "controle_baixa" in seg),
):
    print("  %-26s: %s" % (rot, "ok" if cond else "FALTA"))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python coluna_maior.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_col_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
