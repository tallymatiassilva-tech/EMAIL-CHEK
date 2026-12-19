"""Prepara o projeto para o GitHub bloqueando dados de clientes.

POR QUE
  data/Reembolsos tem 993 pastas com guias e comprovantes reais.
  data/reembolsos.db tem CPF, CNPJ, valores e nomes.
  exports/ tem planilhas com os mesmos dados.
  Nada disso pode ir para repositorio, nem privado.

O QUE FAZ
  1. verifica git e estado do repositorio
  2. cria/completa .gitignore
  3. procura arquivos sensiveis que nao estejam ignorados
  4. estima o volume que subiria
  5. ABORTA com codigo 1 se achar dado de cliente exposto

NAO FAZ commit e NAO faz push.

USO
  python preparar_repo.py
"""
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def l(c="-", n=70):
    print(c * n)


def git(*a):
    try:
        r = subprocess.run(["git"] + list(a), capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "git nao encontrado"


IGNORAR = """# ===== DADOS DE CLIENTES: NUNCA VERSIONAR =====
data/
exports/
*.db
*.sqlite
*.sqlite3
*.bak
*.bak_*
*.log
_teste/
telas/

# ===== AMBIENTE =====
.venv/
venv/
__pycache__/
*.pyc
*.pyo
.pytest_cache/

# ===== SISTEMA =====
Thumbs.db
desktop.ini
.DS_Store
"""

# pastas que jamais podem subir
PROIBIDAS = ("data", "exports", "_teste", "telas", ".venv", "venv")
# extensoes que jamais podem subir
PROIBIDAS_EXT = {".db", ".sqlite", ".sqlite3", ".bak", ".log", ".pyc"}

print()
l("=")
print("1. GIT")
l("=")

rc, out, _ = git("--version")
if rc != 0:
    print("  git nao instalado. https://git-scm.com/download/win")
    sys.exit(1)
print("  %s" % out)

rc, _, _ = git("rev-parse", "--is-inside-work-tree")
ja_existe = rc == 0
print("  repositorio local : %s" % ("SIM" if ja_existe else "NAO (git init)"))

if ja_existe:
    rc, out, _ = git("remote", "-v")
    print("  remotos           : %s" % (out.replace("\n", " | ") or "nenhum"))
    rc, out, _ = git("rev-parse", "--abbrev-ref", "HEAD")
    print("  branch atual      : %s" % out)

print()
l("=")
print("2. .GITIGNORE")
l("=")

gi = Path(".gitignore")
if gi.is_file():
    atual = gi.read_text(encoding="utf-8-sig")
    if "data/" in atual:
        print("  existe e ja ignora data/")
    else:
        gi.write_text(atual.rstrip() + "\n\n" + IGNORAR, encoding="utf-8")
        print("  existia sem data/. COMPLETADO")
else:
    gi.write_text(IGNORAR, encoding="utf-8")
    print("  CRIADO")

# conferir se data/ esta realmente ignorado
rc, out, _ = git("check-ignore", "-v", "data/")
print("  data/ ignorado    : %s" % ("SIM  " + out[:50] if rc == 0 else "NAO <-- PROBLEMA"))

print()
l("=")
print("3. ARQUIVOS SENSIVEIS SOLTOS")
l("=")

expostos = []
for p in Path(".").rglob("*"):
    if not p.is_file():
        continue
    if set(p.parts) & set(PROIBIDAS):
        continue
    if ".git" in p.parts:
        continue
    if p.suffix.lower() in PROIBIDAS_EXT:
        expostos.append(p)

if expostos:
    print("  ENCONTRADOS %d fora das pastas ignoradas:" % len(expostos))
    for p in expostos[:12]:
        print("     %s" % str(p)[:64])
    if len(expostos) > 12:
        print("     ... e mais %d" % (len(expostos) - 12))
    print()
    print("  ABORTANDO. Mova esses arquivos para data/ ou apague antes.")
    print("  Se algum ja estiver versionado, veja a secao 5 abaixo.")
    sys.exit(1)
print("  nenhum. ok")

print()
l("=")
print("4. VOLUME")
l("=")

if not ja_existe:
    pys = list(Path(".").glob("*.py"))
    kb = sum(p.stat().st_size for p in pys) / 1024
    print("  git init sera necessario")
    print("  .py na raiz: %d arquivos, %.0f KB" % (len(pys), kb))
else:
    rc, out, _ = git("status", "--porcelain")
    mud = [x for x in out.splitlines() if x.strip()]
    print("  mudancas pendentes: %d" % len(mud))
    for x in mud[:20]:
        print("     %s" % x[:66])
    if len(mud) > 20:
        print("     ... e mais %d" % (len(mud) - 20))
    # o que esta rastreado dentro de data/
    rc, out, _ = git("ls-files", "data", "exports")
    if out.strip():
        n = len(out.splitlines())
        print()
        print("  ATENCAO: %d arquivo(s) de data/ ou exports/ JA rastreados." % n)
        print("  Rode: git rm -r --cached data exports")
        print("  Isso remove do commit atual, mas nao do historico.")
        sys.exit(1)

print()
l("=")
print("5. PROXIMOS PASSOS")
l("=")
if not ja_existe:
    print("  git init")
    print("  git add .")
    print("  git status              # conferir: nada de data/, exports/, .venv/")
    print('  git commit -m "..."')
    print("  git remote add origin https://github.com/tallymatiassilva-tech/EMAIL-CHEK.git")
    print("  git branch -M main")
    print("  git push -u origin main")
else:
    print("  git add .")
    print("  git status              # conferir a lista")
    print('  git commit -m "..."')
    print("  git push")

print()
print("fim. nada foi commitado.")
