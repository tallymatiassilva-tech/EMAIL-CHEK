"""Estado atual do visualizador no main.py. Somente leitura."""
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

print("=" * 78)
print("1. A CHAMADA NO main.py")
print("=" * 78)
linhas = Path("main.py").read_text(encoding="utf-8-sig").splitlines()
idx = next((k for k, l in enumerate(linhas) if "mostrar_documentos(" in l), None)
if idx is None:
    print("  NAO ENCONTRADA - a tela ficaria sem documento")
else:
    atual = linhas[idx].strip()
    print("  linha %d: %s" % (idx + 1, atual))
    print()
    print("  colunas=3 (lado a lado) : %s" % ("SIM" if "colunas=3" in atual else "NAO"))
    print("  texto do arquivo         : %s"
          % ("desligado" if "texto=False" in atual else "ligado"))

# o bloco esta fora do if guardado?
ini = next((k for k, l in enumerate(linhas)
            if l.strip().startswith("def _texto_pdfs(")), None)
guardado = next((k for k, l in enumerate(linhas)
                 if "guardado = st.session_state.textos.get" in l), None)
if ini is not None and guardado is not None and idx is not None:
    print("  bloco antes do if guardado: %s"
          % ("SIM - sempre desenha" if ini < idx < guardado else "NAO - pode sumir"))

print()
print("=" * 78)
print("2. BACKUPS DO main.py  (do mais antigo ao mais novo)")
print("=" * 78)
baks = sorted(Path(".").glob("main.py.bak_*"), key=lambda p: p.stat().st_mtime)
if not baks:
    print("  nenhum")
for p in baks:
    stt = p.stat()
    n = len(p.read_text(encoding="utf-8-sig").splitlines())
    tem = "com bloco" if "mostrar_documentos(" in p.read_text(encoding="utf-8-sig") else "SEM bloco"
    print("  %-28s %s  %5d linhas  %s" % (
        p.name,
        datetime.fromtimestamp(stt.st_mtime).strftime("%d/%m %H:%M:%S"),
        n, tem))

print()
print("=" * 78)
print("3. visualizador.py")
print("=" * 78)
v = Path("visualizador.py")
if v.is_file():
    t = v.read_text(encoding="utf-8-sig")
    print("  existe, %d bytes" % v.stat().st_size)
    print("  usa db.cursor()        : %s" % ("SIM" if "with db.cursor()" in t else "NAO"))
    print("  usa database.consultar : %s"
          % ("SIM - vai falhar" if "db.consultar(sql" in t else "nao"))
else:
    print("  AUSENTE")
