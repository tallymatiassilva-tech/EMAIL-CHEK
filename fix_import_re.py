"""Adiciona import re em pipeline.py, se faltar.

O patch de data unica usa re.compile no nivel do modulo, mas pipeline.py
nao importava re. Sem isso o modulo nao carrega e todo o pipeline para.
"""
import ast
from pathlib import Path

ALVO = Path("pipeline.py")

raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

if "\nimport re\n" in src or src.startswith("import re\n"):
    print("ja tem import re, nada a fazer")
    raise SystemExit(0)

ancora = "import json\n"
if src.count(ancora) != 1:
    raise SystemExit("ABORTADO: ancora 'import json' nao encontrada uma vez")

src = src.replace(ancora, "import json\nimport re\n", 1)

try:
    ast.parse(src)
except SyntaxError as e:
    raise SystemExit("ABORTADO: sintaxe invalida: %s" % e)

ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("import re adicionado em pipeline.py")
