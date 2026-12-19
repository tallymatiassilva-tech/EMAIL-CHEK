"""Ultimo trecho necessario: _salvar_anexos completo e o uso de email_processado."""
from pathlib import Path

def regiao(nome, ini, fim):
    arq = Path(nome)
    linhas = arq.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    print("=" * 70)
    print("%s (L%d-%d de %d)" % (nome, ini, fim, len(linhas)))
    print("=" * 70)
    for i in range(max(0, ini - 1), min(len(linhas), fim)):
        t = linhas[i].rstrip()
        if t.strip():
            print("%5d | %s" % (i + 1, t[:86]))

regiao("outlook_reader.py", 541, 600)
print()
regiao("outlook_reader.py", 630, 670)
print()
import config
for n in ("EXT_IGNORAR", "EXT_POR_MIME", "EXT_ARQUIVO"):
    v = getattr(config, n, None)
    print("%-14s %s" % (n, v))
