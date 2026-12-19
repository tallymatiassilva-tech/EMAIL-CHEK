"""Conserta o TypeError do _dashboard em main.py.

CAUSA (linha 947)
    _reais(sum(r.get("valor_reembolso_cliente") or 0 for r in registros))
  sum() comeca em 0 (int) e soma "13,42" (str) -> TypeError.
  As colunas de valor do banco sao TEXT com virgula decimal.

O QUE FAZ, NUMA PASSADA
  1. mostra a linha e todas as somas no mesmo padrao
  2. insere o helper _num (texto monetario -> float)
  3. troca sum(X.get("col") or 0 ...) por sum(_num(X.get("col")) ...)
  4. valida a sintaxe por AST e mostra antes/depois
  5. grava com backup
  6. testa a conversao e confirma que main.py volta a importar

IDEMPOTENTE: se _num ja existe, nao duplica.

USO
  python patch_soma_valor.py            # dry-run
  python patch_soma_valor.py --aplicar  # grava e testa
"""
import ast
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
P = Path("main.py")
if not P.is_file():
    sys.exit("main.py nao encontrado")

orig = P.read_text(encoding="utf-8-sig")
ast.parse(orig)
linhas = orig.splitlines()


def l(c="-", n=68):
    print(c * n)


PAD = re.compile(
    r'sum\(\s*(\w+)\.get\("([^"]+)"\)\s+or\s+0\s+for\s+\1\s+in\s+([^)]+)\)'
)

print()
l("=")
print("1. A LINHA E AS DEMAIS SOMAS")
l("=")

for k in range(941, min(951, len(linhas) + 1)):
    marca = ">>" if k == 947 else "  "
    print("  %s %4d | %s" % (marca, k, linhas[k - 1][:58]))

print()
achados = PAD.findall(orig)
print("  somas no padrao: %d" % len(achados))
for var, col, it in achados:
    print("     %s.get(%r) sobre %s" % (var, col, it))

outros = [(k, ln.strip()) for k, ln in enumerate(linhas, 1)
          if "sum(" in ln and "or 0" in ln and not PAD.search(ln)]
print("  outras somas com 'or 0' fora do padrao: %d" % len(outros))
for k, t in outros:
    print("     %4d | %s" % (k, t[:56]))

if not achados:
    print()
    print("  nada no padrao. Nao ha o que trocar.")
    raise SystemExit(0)

HELPER = '''def _num(v):
    """Converte valor monetario em float. O banco grava valor como TEXTO.

    "13,42"       -> 13.42
    "1.342,00"    -> 1342.0
    "R$ 1.342,00" -> 1342.0
    None ou ""    -> 0.0

    Sem isso, sum() comeca em 0 (int) e quebra ao somar str:
    TypeError: unsupported operand type(s) for +: 'int' and 'str'
    """
    import re as _re
    if v is None or v == "" or isinstance(v, bool):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = _re.sub(r"[R$\\s]", "", str(v))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


'''

print()
l("=")
print("2. TROCA")
l("=")

novo, n_troc = PAD.subn(
    r'sum(_num(\1.get("\2")) for \1 in \3)', orig)
print("  somas convertidas: %d" % n_troc)

if "def _num(" in novo:
    print("  helper _num: ja existe, nao duplica")
else:
    pos = novo.find("def _reais(")
    if pos == -1:
        arv = ast.parse(novo)
        n_imp = 0
        for n in arv.body:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                n_imp = n.end_lineno
        pos = sum(len(x) for x in novo.splitlines(keepends=True)[:n_imp])
        print("  _reais nao encontrada: helper apos os imports")
    else:
        print("  helper inserido antes de _reais")
    novo = novo[:pos] + HELPER + novo[pos:]

print()
l("=")
print("3. VALIDACAO")
l("=")

try:
    ast.parse(novo)
    print("  sintaxe            : ok")
except SyntaxError as e:
    print("  sintaxe            : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

if novo.count("def _num(") != 1:
    raise SystemExit("NAO GRAVADO: helper duplicado ou ausente")
if "_num(" not in novo.replace("def _num(", "", 1):
    raise SystemExit("NAO GRAVADO: nenhuma chamada a _num")
if PAD.search(novo):
    raise SystemExit("NAO GRAVADO: sobrou soma no padrao antigo")

print("  helper unico       : ok")
print("  sem soma antiga    : ok")
print("  linhas: %d -> %d" % (len(linhas), len(novo.splitlines())))

print()
print("  ANTES:")
for k in range(946, 949):
    if k <= len(linhas):
        print("   %4d | %s" % (k, linhas[k - 1][:60]))
print("  DEPOIS:")
for k, ln in enumerate(novo.splitlines(), 1):
    if "sum(_num(" in ln:
        print("   %4d | %s" % (k, ln[:60]))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar e testar:")
    print("  python patch_soma_valor.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = P.with_suffix(".py.bak_soma_%s" % stamp)
shutil.copy2(P, bak)
P.write_text(novo, encoding="utf-8")

print()
l("=")
print("4. GRAVADO E TESTADO")
l("=")
print("  backup: %s" % bak.name)

r = subprocess.run(
    [sys.executable, "-c",
     "import main\n"
     "print('import ok')\n"
     "print('13,42    ->', main._num('13,42'))\n"
     "print('1.342,00 ->', main._num('1.342,00'))\n"
     "print('R$ 9,90  ->', main._num('R$ 9,90'))\n"
     "print('None     ->', main._num(None))"],
    capture_output=True, text=True, encoding="utf-8", errors="replace")

for ln in (r.stdout or "").strip().splitlines():
    print("  %s" % ln)
if r.returncode != 0:
    print("  FALHOU. Traceback:")
    for ln in (r.stderr or "").strip().splitlines()[-10:]:
        print("     %s" % ln[:64])
    print()
    print("  Reverter: copy %s main.py" % bak.name)

print()
print("Agora reinicie o Streamlit para o modulo novo entrar em vigor.")
