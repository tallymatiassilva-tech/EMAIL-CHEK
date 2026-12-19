"""Ajusta a lista do nucleo e mostra o diff antes de mover.

Tres perfis:
    --perfil app        mantem app.py, tira main.py e menu_console.py
    --perfil main       mantem main.py, tira app.py e menu_console.py
    --perfil completo   mantem os tres (uso de terminal tambem)

coletar.py sai em todos os perfis, salvo --manter-coletar.

SO LISTA. Nada e movido aqui.
"""
import re
import sys
from pathlib import Path

PERFIL = "app"
for i, a in enumerate(sys.argv):
    if a == "--perfil" and i + 1 < len(sys.argv):
        PERFIL = sys.argv[i + 1]
MANTER_COLETAR = "--manter-coletar" in sys.argv

RAIZES = {"app": ["app.py", "tela_revisar.py"],
          "main": ["main.py", "tela_revisar.py"],
          "completo": ["app.py", "main.py", "tela_revisar.py",
                       "menu_console.py"]}
TIRAR = {"app": ["main.py", "menu_console.py"],
         "main": ["app.py", "menu_console.py"],
         "completo": []}
if not MANTER_COLETAR:
    TIRAR[PERFIL] = TIRAR[PERFIL] + ["coletar.py"]

IMP = re.compile(r"(?m)^\s*(?:import\s+([\w.]+)|from\s+([\w.]+)\s+import)")
PY = sorted(Path(".").glob("*.py"))
NOMES = {p.stem: p for p in PY}


def deps(p):
    t = p.read_text(encoding="utf-8-sig", errors="ignore")
    return {(m.group(1) or m.group(2) or "").split(".")[0]
            for m in IMP.finditer(t)} & set(NOMES)


raizes = [Path(r) for r in RAIZES[PERFIL] if Path(r).is_file()]
fila, nucleo, visto = list(raizes), {p.stem for p in raizes}, set()
while fila:
    p = fila.pop()
    if p.stem in visto:
        continue
    visto.add(p.stem)
    for d in deps(p):
        nucleo.add(d)
        if d not in visto:
            fila.append(NOMES[d])

print("=" * 72)
print("PERFIL: %s   |  nucleo calculado: %d" % (PERFIL, len(nucleo)))
print("=" * 72)
for n in sorted(nucleo):
    p = NOMES[n]
    print("  MANTER  %-32s %6.1f KB" % (p.name, p.stat().st_size / 1024))

print()
print("RAIZES RETIRADAS DO NUCLEO (%d):" % len(TIRAR[PERFIL]))
for nome in TIRAR[PERFIL]:
    if nome in nucleo:
        print("  SAI     %-32s %6.1f KB"
              % (nome, NOMES[Path(nome).stem].stat().st_size / 1024))
    else:
        print("  --      %-32s (nao estava no nucleo)" % nome)

DATA = re.compile(r"_(BACKUP|antes)_\d{8}_\d{6}$|_antes_[a-z]+_\d{8}_\d{6}$", re.I)
backups = [p for p in PY if DATA.search(p.stem) and p.stem not in nucleo]
print()
print("BACKUPS POR DATA (%d) -> _arquivo/:" % len(backups))
for p in backups:
    print("  SAI     %s" % p.name)

resto = [p for p in PY if p.stem not in nucleo
         and Path(p.name).stem not in [Path(x).stem for x in TIRAR[PERFIL]]]
print()
print("RESUMO")
print("  ficam no projeto : %d arquivos" % (len(nucleo) - len(
    [n for n in TIRAR[PERFIL] if n in nucleo])))
print("  vao para _arquivo: %d arquivos" % (len(PY) - (len(nucleo) - len(
    [n for n in TIRAR[PERFIL] if n in nucleo]))))
print()
print("  aplicar: separar_nucleo.py --aplicar com a mesma lista")
print("fim. nada foi movido.")
