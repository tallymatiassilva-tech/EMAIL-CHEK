"""Liga ou desliga o texto do arquivo ao lado dos documentos."""
import shutil
import sys
from datetime import datetime
from pathlib import Path

LIGAR = "--texto" in sys.argv
ALVO = Path("main.py")
linhas = ALVO.read_text(encoding="utf-8-sig").splitlines()

idx = next((k for k, l in enumerate(linhas) if "mostrar_documentos(" in l), None)
if idx is None:
    sys.exit("chamada nao encontrada")

ind = linhas[idx][:len(linhas[idx]) - len(linhas[idx].lstrip())]
args = ["colunas=3", "zoom=1.0"] + ([] if LIGAR else ["texto=False"])
nova = ind + "mostrar_documentos(remessa, %s)" % ", ".join(args)

if linhas[idx].rstrip() == nova:
    print("ja esta assim: %s" % nova.strip())
    raise SystemExit(0)

print("antes: %s" % linhas[idx].strip())
print("depois: %s" % nova.strip())
linhas[idx] = nova

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = Path("main.py.bak_lado_a_lado_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text("\n".join(linhas) + "\n", encoding="utf-8")
print()
print("gravado. backup: %s" % bak.name)
