"""Garante _tela_baixas no nivel de modulo, antes de ROTAS.

CAUSA DO NameError
  A funcao ficou INDENTADA, dentro de outra funcao. Vira nome local e
  ROTAS, no nivel de modulo, nao a enxerga. Comparar apenas numeros de
  linha nao detecta isso, porque a ordem pode estar certa e o escopo nao.

O QUE FAZ
  1. Localiza QUALQUER def _tela_baixas, em qualquer nivel, e mostra a
     indentacao encontrada.
  2. Remove o bloco inteiro, o marcador e as linhas em branco vizinhas.
  3. Reinsere com indentacao ZERO, imediatamente antes de TELAS.
  4. Valida com AST: confirma def de nivel zero e confirma que ela vem
     antes do Assign de ROTAS. So grava se as duas condicoes passarem.

USO
  python consertar_baixas.py            # mostra, nao grava
  python consertar_baixas.py --aplicar  # grava, com backup
"""
import ast
import re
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
MARCA = "# >>> tela baixas"
NOME = "_tela_baixas"

BLOCO = [
    MARCA,
    "def %s():" % NOME,
    '    """Tela gerada de telas/baixas.json pelo criar_tela.py."""',
    "    try:",
    "        from telas import renderizar",
    "    except Exception as e:",
    '        st.error("Nao consegui carregar telas/: %s" % e)',
    "        return",
    '    renderizar("baixas")',
]

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
print("main.py: %d linhas" % len(linhas))

# ---------------------------------------------------------------- inspecao
print()
print("=" * 74)
print("1. OCORRENCIAS DE %s" % NOME)
print("=" * 74)
tree = ast.parse(orig)
ocorrencias = []
for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == NOME:
        ocorrencias.append(node)
        print("  linha %d  coluna %d  %s" % (
            node.lineno, node.col_offset,
            "NIVEL DE MODULO  ok" if node.col_offset == 0
            else "INDENTADA  <-- nome local, nao visivel em ROTAS"))
if not ocorrencias and MARCA not in orig:
    print("  nenhuma. Rode antes: python ligar_baixas.py --aplicar")

pos_rotas = next((k + 1 for k, l in enumerate(linhas)
                  if re.match(r"^ROTAS\s*=", l)), None)
pos_telas = next((k + 1 for k, l in enumerate(linhas)
                  if re.match(r"^TELAS\s*=", l)), None)
print()
print("  TELAS  linha %s" % pos_telas)
print("  ROTAS  linha %s" % pos_rotas)

# ---------------------------------------------------------------- remocao
remover = set()
for node in ocorrencias:
    ini = (node.decorator_list[0].lineno - 1) if node.decorator_list else node.lineno - 1
    for k in range(ini, node.end_lineno):
        remover.add(k)
    k = ini - 1
    while k >= 0 and not linhas[k].strip():
        remover.add(k)
        k -= 1
    if k >= 0 and linhas[k].strip() == MARCA:
        remover.add(k)
    k = node.end_lineno
    while k < len(linhas) and not linhas[k].strip():
        remover.add(k)
        k += 1

for k, l in enumerate(linhas):
    if l.strip() == MARCA and k not in remover:
        remover.add(k)

restantes = [l for k, l in enumerate(linhas) if k not in remover]

# ---------------------------------------------------------------- insercao
alvo_telas = next((k for k, l in enumerate(restantes)
                   if re.match(r"^TELAS\s*=", l)), None)
if alvo_telas is None:
    sys.exit("perdi a linha de TELAS. Nada gravado.")

# duas linhas em branco entre imports e a funcao
restantes[alvo_telas:alvo_telas] = BLOCO + ["", ""]

limpo = []
for l in restantes:
    if not l.strip() and limpo and not limpo[-1].strip():
        if len(limpo) >= 2 and not limpo[-2].strip():
            continue
    limpo.append(l)
restantes = limpo

novo = "\n".join(restantes) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("2. DEPOIS")
print("=" * 74)
for k, l in enumerate(restantes):
    if MARCA in l or re.match(r"^def %s\(" % NOME, l) or \
       re.match(r"^(TELAS|ROTAS)\s*=", l):
        print("%4d | %s" % (k + 1, l[:86]))
print()
print("  removidas: %d linhas" % len(remover))
print("  linhas   : %d -> %d" % (len(linhas), len(restantes)))

# ---------------------------------------------------------------- validacao
print()
print("=" * 74)
print("3. VALIDACAO")
print("=" * 74)
try:
    arvore = ast.parse(novo)
    print("  sintaxe        : ok")
except SyntaxError as e:
    print("  sintaxe        : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

niveis = [n for n in arvore.body
          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
          and n.name == NOME]
if not niveis:
    print("  nivel de modulo: FALHOU, nenhuma def no corpo do modulo")
    raise SystemExit("NAO GRAVADO")
l_def = niveis[0].lineno
print("  nivel de modulo: ok (coluna %d, linha %d)" % (niveis[0].col_offset, l_def))

l_rotas = next((n.lineno for n in arvore.body
                if isinstance(n, ast.Assign)
                and any(getattr(t, "id", "") == "ROTAS" for t in n.targets)), None)
if l_rotas is None:
    print("  ROTAS          : nao encontrado no corpo do modulo")
    raise SystemExit("NAO GRAVADO")
print("  ROTAS          : linha %d" % l_rotas)

if l_def >= l_rotas:
    print("  antes de ROTAS : FALHOU (%d >= %d)" % (l_def, l_rotas))
    raise SystemExit("NAO GRAVADO")
print("  antes de ROTAS : ok (%d < %d)" % (l_def, l_rotas))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python consertar_baixas.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_escopo_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Agora: Ctrl+C no terminal do Streamlit e suba de novo.")
