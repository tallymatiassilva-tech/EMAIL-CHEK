"""Liga tela_planilha() no main.py, dentro de _tela_consulta.

Idempotente, com compile() antes de gravar e backup datado.
Nao altera nada alem de inserir o bloco.
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

if "tela_planilha(" in orig:
    print("tela_planilha ja presente. Nada a fazer.")
    raise SystemExit(0)

ini = next((k for k, l in enumerate(linhas)
            if re.match(r"^def _tela_consulta\(", l)), None)
if ini is None:
    sys.exit("_tela_consulta nao encontrado")

pos = ini + 1
if pos < len(linhas) and linhas[pos].strip().startswith('"""'):
    if linhas[pos].strip().count('"""') >= 2:
        pos += 1
    else:
        pos += 1
        while pos < len(linhas) and '"""' not in linhas[pos]:
            pos += 1
        pos += 1

BLOCO = [
    "",
    "    from planilha_drive import tela_planilha",
    "",
    "    st.divider()",
    "    tela_planilha()",
]

novas = linhas[:pos] + BLOCO + linhas[pos:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

try:
    compile(novo, "main.py", "exec")
    print("sintaxe ok. linhas: %d -> %d" % (len(linhas), len(novas)))
except SyntaxError as e:
    raise SystemExit("NAO GRAVADO: sintaxe invalida na linha %s: %s"
                     % (e.lineno, e.msg))

if not APLICAR:
    print("Nada gravado. Use --aplicar.")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_planilha_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print("GRAVADO. Backup: %s" % bak.name)
