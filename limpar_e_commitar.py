"""Move o que nao e do app para _arquivo/ e prepara o commit.

--perfil app|main|completo   qual interface e a viva
--manter-coletar             nao tira coletar.py
--aplicar                    executa. Sem isso, so lista.

NAO roda git. Imprime os comandos para voce colar.
"""
import re
import shutil
import sys
from pathlib import Path

PERFIL = "app"
for i, a in enumerate(sys.argv):
    if a == "--perfil" and i + 1 < len(sys.argv):
        PERFIL = sys.argv[i + 1]
APLICAR = "--aplicar" in sys.argv
MANTER_COLETAR = "--manter-coletar" in sys.argv

RAIZES = {"app": ["app.py", "tela_revisar.py"],
          "main": ["main.py", "tela_revisar.py"],
          "completo": ["app.py", "main.py", "tela_revisar.py", "menu_console.py"]}
TIRAR = {"app": ["main.py", "menu_console.py"],
         "main": ["app.py", "menu_console.py"],
         "completo": []}

if PERFIL not in RAIZES:
    raise SystemExit("perfil invalido: use app, main ou completo")

IMP = re.compile(r"(?m)^\s*(?:import\s+([\w.]+)|from\s+([\w.]+)\s+import)")
DATA = re.compile(r"_(BACKUP|antes)_\d{8}_\d{6}$|_antes_[a-z]+_\d{8}_\d{6}$", re.I)
PY = sorted(Path(".").glob("*.py"))
NOMES = {p.stem: p for p in PY}


def deps(p):
    t = p.read_text(encoding="utf-8-sig", errors="ignore")
    return {(m.group(1) or m.group(2) or "").split(".")[0]
            for m in IMP.finditer(t)} & set(NOMES)


raizes = [Path(r) for r in RAIZES[PERFIL] if Path(r).is_file()]
if not raizes:
    raise SystemExit("nenhuma raiz do perfil existe nesta pasta")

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

sair = {Path(n).stem for n in TIRAR[PERFIL]}
if not MANTER_COLETAR:
    sair.add("coletar")
if PERFIL != "completo":
    sair.discard(Path(RAIZES[PERFIL][0]).stem)

nucleo_final = {n for n in nucleo if n not in sair}
fora = [p for p in PY if p.stem not in nucleo_final]

backups = sorted(p.name for p in fora if DATA.search(p.stem))

print("=" * 74)
print("PERFIL %s | ficam %d | saem %d | de %d" %
      (PERFIL, len(nucleo_final), len(fora), len(PY)))
print("=" * 74)
for n in sorted(nucleo_final):
    print("  FICA  %-32s %6.1f KB" % (NOMES[n].name, NOMES[n].stat().st_size / 1024))

print()
print("  backups por data que saem: %d" % len(backups))
for b in backups:
    print("    %s" % b)

if not APLICAR:
    print()
    print("  DRY-RUN. aplicar: python limpar_e_commitar.py --perfil %s --aplicar" % PERFIL)
    raise SystemExit(0)

destino = Path("_arquivo")
destino.mkdir(exist_ok=True)
movidos = 0
for p in fora:
    alvo = destino / p.name
    if alvo.exists():
        alvo = destino / ("%s_dup%s" % (p.stem, p.suffix))
    shutil.move(str(p), str(alvo))
    movidos += 1
print()
print("  movidos para _arquivo/: %d" % movidos)

gi = Path(".gitignore")
if not gi.exists():
    gi.write_text(
        ".venv/\n__pycache__/\n*.pyc\n_arquivo/\n_backups/\n"
        "data/\nexportacoes/\n*.db\n*.sqlite*\n*.pdf\n*.msg\n*.eml\n"
        "*.zip\n*.xlsx\n*.xls\n*.csv\n*.png\n*.jpg\n*.jpeg\n*.gif\n"
        "_logs/\nlogs/\n.env\n", encoding="utf-8")
    print("  .gitignore criado")

nomes = sorted(NOMES[n].name for n in nucleo_final)
Path("commit_nucleo.txt").write_text("\n".join(nomes) + "\n", encoding="utf-8")
print("  commit_nucleo.txt: %d nomes" % len(nomes))

print()
print("=" * 74)
print("COLE ISTO NO TERMINAL (revise antes)")
print("=" * 74)
print()
print("git init")
print("git add .gitignore")
print('git commit -m "gitignore: exclui dados, anexos e backups"')
print("Get-Content commit_nucleo.txt | ForEach-Object { git add $_ }")
print('git commit -m "app: nucleo funcional"')
print("git remote add origin https://github.com/tallymatiassilva-tech/EMAIL-CHEK.git")
print("git branch -M main")
print("git push -u origin main")
print()
print("  ANTES do push: torne o repo PRIVADO em Settings > General.")
print("  Ele esta publico hoje, e repositorio publico expoe o codigo.")
