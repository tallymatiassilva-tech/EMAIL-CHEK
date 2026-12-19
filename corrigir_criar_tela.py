"""Corrige criar_tela.py: replace() exige str no segundo argumento.

CAUSA
  "limite" vem do JSON como numero. O gerador fazia
  saida.replace(marca, valor) com valor int, e str.replace quebra.

O QUE FAZ
  Troca a interpolacao para str(valor), cobrindo qualquer tipo que
  venha da regra (int, float, bool, None).

IDEMPOTENTE
  Se o arquivo ja estiver corrigido, nao altera nada.
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ALVO = Path("criar_tela.py")
if not ALVO.is_file():
    sys.exit("criar_tela.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")

if "saida.replace(marca, str(valor))" in orig:
    print("ja corrigido. Nada a fazer.")
    raise SystemExit(0)

padrao = re.compile(
    r"^(\s*)saida = saida\.replace\(marca, valor\)\s*$", re.M)
novo, n = padrao.subn(r"\1saida = saida.replace(marca, str(valor))", orig)

if not n:
    sys.exit("padrao nao encontrado. O arquivo mudou de forma inesperada; "
             "cole a saida de  Select-String criar_tela.py -Pattern replace")

# garante que nao ficou nenhum replace sem str
sobrou = [l for l in novo.splitlines()
          if "saida.replace(" in l and "str(valor)" not in l]
if sobrou:
    print("ainda ha replace sem str:")
    for l in sobrou:
        print("  " + l.strip())

try:
    compile(novo, "criar_tela.py", "exec")
except SyntaxError as e:
    sys.exit("NAO GRAVADO: sintaxe invalida na linha %s: %s" % (e.lineno, e.msg))

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_replace_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")

print("corrigido em %d linha(s)" % n)
print("backup: %s" % bak.name)
