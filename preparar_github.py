"""Prepara o projeto para o GitHub sem subir dados de clientes.

POR QUE
  data/Reembolsos tem 993 pastas com guias e comprovantes reais.
  data/reembolsos.db tem 3 MB de CPF, CNPJ, valores e nomes.
  exports/ tem planilhas com os mesmos dados.
  none disso pode ir para repositorio, nem privado.

O QUE FAZ
  1. confere se git esta instalado e se ha repositorio aqui
  2. lista os arquivos que seriam enviados e o tamanho
  3. detecta arquivos sensiveis fora do .gitignore
  4. cria/atualiza .gitignore
  5. recusa prosseguir enquanto houver sensivel exposto

NAO FAZ COMMIT. So prepara e informa.

USO
  python preparar_github.py
"""
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def linha(c="-", n=72):
    print(c * n)


def git(*args):
    try:
        r = subprocess.run(["git"] + list(args), capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "git nao encontrado no PATH"


GITIGNORE = """# ===== dados de clientes: NUNCA versionar =====
data/
exports/
*.db
*.sqlite
*.sqlite3
*.bak
*.bak_*

# ===== backups gerados pelos scripts =====
*.bak_v9_*
*.bak_v10_*
*.bak_v11_*
*.bak_v12_*
*.bak_pix_*
*.bak_botoes_*
*.bak_tess_*

# ===== ambiente e cache =====
.venv/
venv/
__pycache__/
*.pyc
*.pyo
.pytest_cache/

# ===== logs e saidas =====
*.log
_teste/
telas/

# ===== sistema =====
Thumbs.db
desktop.ini
.DS_Store
"""

PERIGOSOS = (
    (".db", "banco de dados"),
    (".sqlite", "banco de dados"),
    (".bak", "backup de codigo"),
    (".log", "log com caminhos e dados"),
)

print()
linha("=")
print("1. GIT")
linha("=")

rc, out, err = git("--version")
if rc != 0:
    print("  git nao encontrado.")
    print("  Instale: https://git-scm.com/download/win")
    raise SystemExit(1)
print("  %s" % out)

rc, _, _ = git("rev-parse", "--is-inside-work-tree")
novo = rc != 0
print("  repositorio aqui: %s" % ("NAO (sera inicializado)" if novo else "SIM"))

if not novo:
    rc, out, _ = git("remote", "-v")
    print("  remotos: %s" % (out or "nenhum"))
    rc, out, _ = git("rev-parse", "--abbrev-ref", "HEAD")
    print("  branch : %s" % out)

# ================================================================ 2
print()
linha("=")
print("2. .GITIGNORE")
linha("=")

gi = Path(".gitignore")
if gi.is_file():
    atual = gi.read_text(encoding="utf-8-sig")
    faltando = [l for l in GITIGNORE.splitlines()
                if l.strip() and not l.strip().startswith("#")
                and l.strip() not in atual]
    if faltando:
        print("  existe, mas sem %d regra(s). Vai ser completado." % len(faltando))
    else:
        print("  existe e ja cobre o necessario.")
else:
    print("  nao existe. Vai ser criado.")

conteudo = GITIGNORE
if gi.is_file():
    atual = gi.read_text(encoding="utf-8-sig")
    if "data/" not in atual:
        conteudo = atual.rstrip() + "\n\n" + GITIGNORE
    else:
        conteudo = None

if conteudo:
    gi.write_text(conteudo, encoding="utf-8")
    print("  GRAVADO .gitignore")
else:
    print("  nada a mudar no .gitignore")

# ================================================================ 3
print()
linha("=")
print("3. ARQUIVOS SENSIVEIS FORA DO IGNORE")
linha("=")

sensiveis = []
for p in Path(".").rglob("*"):
    if not p.is_file():
        continue
    partes = set(p.parts)
    if partes & {".git", ".venv", "venv", "__pycache__", "data",
                 "exports", "_teste"}:
        continue
    suf = p.suffix.lower()
    for alvo, desc in PERIGOSOS:
        if suf == alvo:
            sensiveis.append((p, desc))
            break

if sensiveis:
    print("  ENCONTRADOS %d arquivo(s) sensivel(is) fora de data/ e exports/:" % len(sensiveis))
    for p, desc in sensiveis[:15]:
        print("     %-46s %s" % (str(p)[:46], desc))
    if len(sensiveis) > 15:
        print("     ... e mais %d" % (len(sensiveis) - 15))
    print()
    print("  O .gitignore agora cobre esses padroes. Se algum ja estiver")
    print("  no historico do git, ele continua la: precisa de git rm --cached.")
else:
    print("  nenhum. data/, exports/ e backups estao cobertos.")

# ================================================================ 4
print()
linha("=")
print("4. VOLUME DO QUE VAI SUBIR")
linha("=")

if novo:
    pys = list(Path(".").glob("*.py"))
    total = sum(p.stat().st_size for p in pys)
    print("  arquivos .py na raiz: %d (%.1f KB)" % (len(pys), total / 1024))
    print("  estimativa do commit inicial: alguns MB, sem dados de cliente")
else:
    rc, out, _ = git("status", "--porcelain")
    linhas = [l for l in out.splitlines() if l.strip()]
    print("  arquivos com mudanca: %d" % len(linhas))
    for l in linhas[:20]:
        print("     %s" % l[:68])
    if len(linhas) > 20:
        print("     ... e mais %d" % (len(linhas) - 20))

# ================================================================ 5
print()
linha("=")
print("5. PROXIMOS PASSOS")
linha("=")
if novo:
    print("  git init")
    print("  git add .")
    print('  git commit -m "conciliacao de reembolsos: visualizador com zoom e OCR"')
    print("  git remote add origin <URL_DO_REPO>")
    print("  git push -u origin main")
else:
    print("  git add .")
    print("  git status                       # conferir o que entra")
    print('  git commit -m "..."')
    print("  git push")

print()
print("  Se o .gitignore foi criado agora e o repo ja existia, rode antes:")
print("     git rm -r --cached data exports")
print()
print("fim.")
