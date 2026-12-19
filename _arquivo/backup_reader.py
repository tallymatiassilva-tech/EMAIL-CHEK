import ast, hashlib, shutil
from datetime import datetime
from pathlib import Path

origem = Path("outlook_reader.py")
if not origem.is_file():
    raise SystemExit("ABORTADO: outlook_reader.py nao esta nesta pasta.")

destino = Path("outlook_reader_BACKUP_%s.py" % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(origem, destino)

h1 = hashlib.sha256(origem.read_bytes()).hexdigest()
h2 = hashlib.sha256(destino.read_bytes()).hexdigest()
if h1 != h2:
    raise SystemExit("ABORTADO: backup nao confere.")

ast.parse(origem.read_text(encoding="utf-8-sig"))
print("BACKUP OK:", destino.name)
