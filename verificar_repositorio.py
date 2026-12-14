"""Compara a maquina com o repositorio remoto. LE SOMENTE.

Verifica, em ordem:
  1. se o commit local e o remoto sao o mesmo
  2. se ha alteracao nao commitada
  3. se algum arquivo rastreado difere em conteudo (por hash)
  4. arquivos no remoto que nao existem na maquina
  5. arquivos na maquina que deveriam estar no remoto e nao estao

NAO faz commit, NAO faz push, NAO altera arquivo.
"""
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def git(*args):
    r = subprocess.run(
        ["git"] + list(args),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


print("=" * 78)
print("COMMIT")
print("=" * 78)

_, head, _ = git("rev-parse", "HEAD")
_, remoto, _ = git("rev-parse", "origin/main")
_, branch, _ = git("rev-parse", "--abbrev-ref", "HEAD")

print("  branch local     : %s" % branch)
print("  commit local     : %s" % head)
print("  commit remoto    : %s" % remoto)

if head == remoto:
    print("  SITUACAO         : IDENTICOS")
else:
    print("  SITUACAO         : DIFERENTES")

print()
print("=" * 78)
print("ARQUIVOS NAO COMMITADOS")
print("=" * 78)
_, status, _ = git("status", "--short")
if status:
    for linha in status.splitlines():
        print("  " + linha)
    print()
    print("  %d entrada(s). Revise antes de qualquer commit."
          % len(status.splitlines()))
else:
    print("  nenhuma. A maquina nao tem alteracao pendente.")

print()
print("=" * 78)
print("CONTEUDO DOS ARQUIVOS RASTREADOS")
print("=" * 78)

_, diff, _ = git("diff", "HEAD", "origin/main", "--stat")
if diff:
    print("  DIFERENCA entre local e remoto:")
    for linha in diff.splitlines():
        print("    " + linha)
else:
    print("  nenhuma diferenca de conteudo nos arquivos rastreados.")

print()
print("=" * 78)
print("INVENTARIO")
print("=" * 78)

_, lista, _ = git("ls-files")
locais = [x for x in lista.splitlines() if x.strip()]
print("  arquivos rastreados no commit : %d" % len(locais))

_, arvore, _ = git("ls-tree", "-r", "--name-only", "origin/main")
remotos = [x for x in arvore.splitlines() if x.strip()]
print("  arquivos no remoto            : %d" % len(remotos))

so_remoto = sorted(set(remotos) - set(locais))
so_local = sorted(set(locais) - set(remotos))

if so_remoto:
    print()
    print("  NO REMOTO E NAO NA MAQUINA (%d):" % len(so_remoto))
    for f in so_remoto[:30]:
        print("     %s" % f)
    if len(so_remoto) > 30:
        print("     ... e mais %d" % (len(so_remoto) - 30))

if so_local:
    print()
    print("  NA MAQUINA E NAO NO REMOTO (%d):" % len(so_local))
    for f in so_local[:30]:
        print("     %s" % f)
    if len(so_local) > 30:
        print("     ... e mais %d" % (len(so_local) - 30))

if not so_remoto and not so_local:
    print("  mesma lista de arquivos nos dois lados.")

print()
print("=" * 78)
print("ARQUIVOS CRITICOS: HASH LOCAL x REMOTO")
print("=" * 78)

criticos = [
    "pipeline.py",
    "pdf_reader.py",
    "database.py",
    "conciliation_engine.py",
    "persistence.py",
    "export_excel.py",
    "document_classifier.py",
    "config.py",
    "main.py",
    "app.py",
]

for nome in criticos:
    p = Path(nome)
    _, h_local, _ = git("hash-object", nome) if p.is_file() else (1, "", "")
    _, h_remoto, _ = git("rev-parse", "origin/main:%s" % nome)
    if not p.is_file():
        print("  %-26s AUSENTE na maquina" % nome)
    elif h_local and h_local == h_remoto:
        print("  %-26s OK  (%s)" % (nome, h_local[:12]))
    elif not h_remoto:
        print("  %-26s nao existe no remoto" % nome)
    else:
        print("  %-26s DIFERENTE  local %s x remoto %s"
              % (nome, h_local[:12], h_remoto[:12]))

print()
print("=" * 78)
print("DADOS SENSIVEIS NO REMOTO")
print("=" * 78)

_, tudo, _ = git("ls-tree", "-r", "--name-only", "origin/main")
suspeitos = [
    f for f in tudo.splitlines()
    if any(f.lower().endswith(e) for e in
           (".pdf", ".jpg", ".jpeg", ".png", ".db", ".xlsx", ".xls", ".csv", ".log"))
    or "_BACKUP_" in f or "_antes_" in f or f.endswith(".bak")
]

if suspeitos:
    print("  ATENCAO: %d arquivo(s) de dado ou backup ainda no remoto:" % len(suspeitos))
    for f in suspeitos[:40]:
        print("     %s" % f)
else:
    print("  nenhum PDF, imagem, banco, planilha, log ou copia de backup no remoto.")
    print("  Bom sinal para a seguranca dos dados.")

print()
print("=" * 78)
print("PASTAS DE TRABALHO QUE PRECISAM ESTAR IGNORADAS")
print("=" * 78)

for pasta in ("_backups", "backups", "_lixeira", "_quarentena",
              "_candidatos", "_duplicados_pasta", "_teste_corpo",
              "_vinculo_temp", "data", "logs", "cd", "Tesseract-OCR", "ui"):
    p = Path(pasta)
    if not p.is_dir():
        continue
    rc, _, _ = git("check-ignore", "-q", pasta)
    estado = "IGNORADA" if rc == 0 else "RASTREADA!"
    print("  %-22s %s" % (pasta, estado))

print()
print("fim. nada foi alterado.")
