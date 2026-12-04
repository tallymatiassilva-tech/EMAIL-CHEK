import ast, hashlib, shutil, sys
from datetime import datetime
from pathlib import Path

ALVO = Path("outlook_reader.py")
src = ALVO.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")

if "destino.mkdir(parents=True, exist_ok=True)" in src:
    sys.exit("ABORTADO: a correcao do caminho ja esta aplicada.")

ANTES = "    salvos: list[Path] = []\n    falhas = []\n"
DEPOIS = (
    "    # SaveAsFile roda dentro do Outlook, e ele resolve caminho\n"
    "    # relativo contra o diretorio de trabalho DELE, nao o do Python.\n"
    "    # Caminho relativo aqui vira 0x80070003, 'O caminho nao existe',\n"
    "    # e todos os anexos sao recusados.\n"
    "    destino = Path(destino).resolve()\n"
    "    destino.mkdir(parents=True, exist_ok=True)\n"
    "\n"
    "    salvos: list[Path] = []\n"
    "    falhas = []\n"
)

if src.count(ANTES) != 1:
    sys.exit("ABORTADO: nao achei o bloco de inicializacao de _salvar_anexos.")

src = src.replace(ANTES, DEPOIS, 1)

if "destino = Path(destino).resolve()" not in src:
    sys.exit("ABORTADO: a substituicao nao entrou.")

ast.parse(src)

raw = ALVO.read_bytes()
bak = Path("outlook_reader_antes_caminho_%s.py" % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(ALVO, bak)
if hashlib.sha256(bak.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
    sys.exit("ABORTADO: backup nao confere.")

ALVO.write_bytes(src.replace("\n", "\r\n" if b"\r\n" in raw else "\n").encode("utf-8"))
print("PATCH APLICADO em outlook_reader.py")
print("backup:", bak.name)
