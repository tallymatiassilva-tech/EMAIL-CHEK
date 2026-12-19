from pathlib import Path
from datetime import datetime

IGNORAR = {"data", "exports", "logs", "__pycache__", ".venv", "backups", "saida"}
EXT_IGNORAR = {".xlsx", ".db", ".log", ".sqlite", ".bak", ".png", ".pdf"}

linhas = []
for p in Path(".").rglob("*"):
    if not p.is_file() or p.suffix.lower() in EXT_IGNORAR:
        continue
    if set(p.parts) & IGNORAR:
        continue
    st = p.stat()
    linhas.append((datetime.fromtimestamp(st.st_mtime), str(p), st.st_size))

linhas.sort(reverse=True)
print(f"{'modificado':<18} {'arquivo':<44} bytes")
print("-" * 70)
for m, nome, tam in linhas[:25]:
    print(f"{m:%d/%m %H:%M:%S}   {nome:<44} {tam}")
