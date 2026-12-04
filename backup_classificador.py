import ast, hashlib, shutil
from datetime import datetime
from pathlib import Path

marca = datetime.now().strftime("%Y%m%d_%H%M%S")
for nome in ("document_classifier.py", "outlook_reader.py"):
    origem = Path(nome)
    if not origem.is_file():
        raise SystemExit("ABORTADO: %s nao esta nesta pasta." % nome)
    destino = origem.with_name("%s_BACKUP_%s.py" % (origem.stem, marca))
    shutil.copy2(origem, destino)
    h1 = hashlib.sha256(origem.read_bytes()).hexdigest()
    h2 = hashlib.sha256(destino.read_bytes()).hexdigest()
    if h1 != h2:
        raise SystemExit("ABORTADO: backup de %s nao confere." % nome)
    ast.parse(origem.read_text(encoding="utf-8-sig"))
    print("BACKUP OK:", destino.name)
