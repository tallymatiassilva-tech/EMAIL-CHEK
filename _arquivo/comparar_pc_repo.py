"""Compara o que esta no PC com o que esta no repositorio Git.

LEITURA APENAS. Nao faz commit, nao faz push, nao altera arquivo.

RESPONDE
    1. existe repositorio? para onde aponta? qual branch?
    2. quantos commits locais ainda nao subiram
    3. o que esta no PC e NAO esta no repositorio
    4. o que esta no repositorio e NAO existe mais no PC
    5. o que o .gitignore esconde
    6. se dado de cliente esta rastreado (LGPD)
"""
import subprocess
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

IGNORAR_DIR = {".git", ".venv", "venv", "__pycache__", ".idea", ".vscode",
               "node_modules", ".pytest_cache", "site-packages"}
# pastas de dado que NAO devem estar no repo
SENSIVEL_DIR = {"reembolsos", "exportacoes", "_backups", "data", "backups"}
SENSIVEL_EXT = {".db", ".sqlite", ".sqlite3", ".pdf", ".msg", ".csv",
                ".xlsx", ".xls", ".png", ".jpg", ".jpeg", ".eml"}


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="ignore")
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def existe_repo():
    codigo, saida, _ = git("rev-parse", "--is-inside-work-tree")
    return codigo == 0 and saida.strip() == "true"


def pasta_repo():
    _, saida, _ = git("rev-parse", "--show-toplevel")
    return Path(saida.strip()) if saida.strip() else Path.cwd()


print("=" * 78)
print("1. O REPOSITORIO")
print("=" * 78)

if not existe_repo():
    print("  Nao existe repositorio Git nesta pasta.")
    print("  Isso responde a pergunta: NADA do que esta aqui esta versionado.")
    print()
    print("  Caminho atual: %s" % Path.cwd())
    print()
    print("  Para criar o repo depois de revisar o .gitignore:")
    print("    git init")
    print("    git add .gitignore")
    print("    git commit -m \"estrutura inicial\"")
    raise SystemExit(0)

RAIZ = pasta_repo()
print("  raiz        : %s" % RAIZ)

_, remoto, _ = git("remote", "-v")
if remoto:
    vistas = set()
    for linha in remoto.splitlines():
        partes = linha.split()
        if len(partes) >= 2 and partes[1] not in vistas:
            vistas.add(partes[1])
            print("  remote      : %s" % partes[1])
else:
    print("  remote      : NENHUM (repositorio so local)")

_, branch, _ = git("branch", "--show-current")
print("  branch      : %s" % (branch or "(detached)"))

_, ultimo, _ = git("log", "-1", "--format=%h %ad %s", "--date=short")
print("  ultimo commit: %s" % (ultimo or "(nenhum commit)"))

_, upstream, _ = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
if upstream:
    print("  upstream    : %s" % upstream)
    c1, frente, _ = git("rev-list", "--count", "@{u}..HEAD")
    c2, tras, _ = git("rev-list", "--count", "HEAD..@{u}")
    print("  commits locais nao enviados : %s" % (frente if c1 == 0 else "?"))
    print("  commits no remoto nao baixados: %s" % (tras if c2 == 0 else "?"))
    if c1 == 0 and frente == "0":
        print("  -> o GitHub tem tudo que voce commitou")
else:
    print("  upstream    : nenhum. O branch local nao acompanha o remoto.")

# ------------------------------------------------------------ 2. arquivos
print()
print("=" * 78)
print("2. ARQUIVOS: PC x REPOSITORIO")
print("=" * 78)

_, rastreados_txt, _ = git("ls-files")
rastreados = set(rastreados_txt.splitlines())
_, novos_txt, _ = git("ls-files", "--others", "--exclude-standard")
novos = set(novos_txt.splitlines())
_, ignorados_txt, _ = git("ls-files", "--others", "--ignored",
                          "--exclude-standard")
ignorados = set(ignorados_txt.splitlines())
_, alterados_txt, _ = git("diff", "--name-only")
alterados = set(alterados_txt.splitlines())

no_disco = set()
for p in RAIZ.rglob("*"):
    if not p.is_file():
        continue
    if any(x in IGNORAR_DIR for x in p.parts):
        continue
    try:
        no_disco.add(str(p.relative_to(RAIZ)).replace("\\", "/"))
    except ValueError:
        continue

so_no_pc = no_disco - rastreados
so_no_repo = rastreados - no_disco

print("  arquivos rastreados (no repo)      : %d" % len(rastreados))
print("  arquivos no disco                  : %d" % len(no_disco))
print("  novos, ainda sem versionar         : %d" % len(novos))
print("  modificados e nao commitados       : %d" % len(alterados))
print("  ignorados pelo .gitignore          : %d" % len(ignorados))
print()
print("  SO NO PC (nao estao no repositorio): %d" % len(so_no_pc))
print("  SO NO REPO (apagados do disco)    : %d" % len(so_no_repo))

# ------------------------------------------------------------ 3. detalhe
def por_ext(conjunto):
    return Counter(Path(x).suffix.lower() or "(sem ext)" for x in conjunto)


if so_no_pc:
    print()
    print("-" * 78)
    print("  O QUE ESTA NO PC E NAO ESTA NO REPOSITORIO")
    print("-" * 78)
    for ext, n in por_ext(so_no_pc).most_common(12):
        print("    %-10s %4d" % (ext, n))

    py = sorted(x for x in so_no_pc if x.lower().endswith(".py"))
    if py:
        print()
        print("  arquivos .py fora do repositorio: %d" % len(py))
        for x in py[:40]:
            print("    %s" % x)
        if len(py) > 40:
            print("    ... e mais %d" % (len(py) - 40))

if so_no_repo:
    print()
    print("-" * 78)
    print("  O QUE ESTA NO REPOSITORIO E NAO ESTA NO PC")
    print("-" * 78)
    for x in sorted(so_no_repo)[:30]:
        print("    %s" % x)
    if len(so_no_repo) > 30:
        print("    ... e mais %d" % (len(so_no_repo) - 30))

# ------------------------------------------------------------ 4. LGPD
print()
print("=" * 78)
print("3. DADO DE CLIENTE RASTREADO (LGPD)")
print("=" * 78)

sensivel = []
for x in rastreados:
    p = Path(x)
    partes = {s.lower() for s in p.parts[:-1]}
    if partes & SENSIVEL_DIR or p.suffix.lower() in SENSIVEL_EXT:
        sensivel.append(x)

print("  arquivos sensiveis rastreados: %d" % len(sensivel))
if sensivel:
    print()
    print("  ATENCAO: estes arquivos estao no historico do Git.")
    print("  Tornar o repo privado NAO os remove de commit antigo.")
    for x in sensivel[:25]:
        print("    %s" % x)
    if len(sensivel) > 25:
        print("    ... e mais %d" % (len(sensivel) - 25))
else:
    print("  Nenhum PDF, planilha, banco ou pasta de dados rastreado.")
    print("  O .gitignore esta fazendo o trabalho dele.")

# ------------------------------------------------------------ 5. gitignore
print()
print("=" * 78)
print("4. O QUE O .gitignore ESCONDE")
print("=" * 78)
gi = RAIZ / ".gitignore"
if gi.is_file():
    regras = [l.strip() for l in gi.read_text(encoding="utf-8",
                                              errors="ignore").splitlines()
              if l.strip() and not l.strip().startswith("#")]
    print("  .gitignore : %d regra(s)" % len(regras))
    for r in regras[:20]:
        print("    %s" % r)
    if len(regras) > 20:
        print("    ... e mais %d" % (len(regras) - 20))
    print()
    for ext, n in por_ext(ignorados).most_common(10):
        print("    ignorado %-10s %4d arquivo(s)" % (ext, n))
else:
    print("  NAO EXISTE .gitignore nesta raiz.")
    print("  Sem ele, um 'git add .' colocaria dado de cliente no repo.")

# ------------------------------------------------------------ 6. veredito
print()
print("=" * 78)
print("5. VEREDITO")
print("=" * 78)
if not so_no_pc and not alterados and not novos:
    print("  O repositorio e o PC estao identicos. Nada pendente.")
elif so_no_pc:
    print("  %d arquivo(s) do PC nao estao no repositorio." % len(so_no_pc))
    if novos:
        print("  Destes, %d sao novos e o Git ja os reconhece." % len(novos))
    print()
    print("  Para versionar o codigo (NUNCA use 'git add .' antes de")
    print("  conferir o .gitignore):")
    print("    git status --short")
    print("    git add *.py .gitignore")
    print("    git commit -m \"scripts de diagnostico e patches\"")
    print("    git push")
else:
    print("  Todo arquivo do PC esta versionado.")
if alterados:
    print()
    print("  %d arquivo(s) modificados sem commit:" % len(alterados))
    for x in sorted(alterados)[:15]:
        print("    %s" % x)

print()
print("fim. nada foi alterado.")
