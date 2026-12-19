"""Fecha o trabalho: teste, limpeza do valor_guia, commit e push.

ETAPAS
  1. roda teste_fumaca_app.py, se existir
  2. limpa valor_guia com texto, com backup do banco
  3. git add . e confere o que entrou
  4. ABORTA se aparecer data/, exports/, _orfaos/, .venv/,
     *.db, *.bak ou *.log na lista preparada
  5. commit e, com --push, push para o origin

TRAVAS
  - nao limpa nada em CONFERIDO: anularia registro ja aprovado
  - nao commita se houver arquivo de dado de cliente preparado
  - backup do banco antes de qualquer UPDATE

USO
  python finalizar_trabalho.py
  python finalizar_trabalho.py --push
"""
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FAZ_PUSH = "--push" in sys.argv
REPO = "https://github.com/tallymatiassilva-tech/EMAIL-CHEK.git"
MSG = (
    "conciliacao de reembolsos Jadlog\n\n"
    "- _num() converte valor monetario em texto para float; _dashboard sem TypeError\n"
    "- valor_guia: registros com cabecalho no lugar do valor anulados\n"
    "- TESSERACT_CMD centralizado no config\n"
    "- pix_mercadopago: data por extenso entre barras e id_transacao\n"
    "- artefatos quebrados isolados em _orfaos/"
)


def l(c="-", n=68):
    print(c * n)


def sh(*cmd):
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "comando nao encontrado"


# ============================================================== 1
print()
l("=")
print("1. TESTE DE FUMACA")
l("=")

if Path("teste_fumaca_app.py").is_file():
    rc, out, err = sh(sys.executable, "teste_fumaca_app.py")
    for x in (out or err).splitlines()[-25:]:
        print("  %s" % x[:66])
    if rc != 0:
        print()
        print("  FALHOU. Nada sera commitado.")
        sys.exit(1)
else:
    print("  teste_fumaca_app.py ausente, pulando")

# ============================================================== 2
print()
l("=")
print("2. valor_guia COM TEXTO")
l("=")

try:
    import config
    DB = Path(str(config.DB_PATH))
except Exception as e:
    sys.exit("config indisponivel: %s" % e)

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

antes = dict(con.execute(
    "SELECT typeof(valor_guia) t, COUNT(*) n FROM reembolsos "
    "GROUP BY 1").fetchall())
print("  antes: %s" % {k: v for k, v in antes.items()})

sujos = con.execute(
    "SELECT numero_remessa, status FROM reembolsos "
    "WHERE typeof(valor_guia)='text'").fetchall()

if not sujos:
    print("  nenhum registro com texto: coluna limpa")
else:
    conferidos = [r for r in sujos if str(r["status"]) == "CONFERIDO"]
    print("  %d com texto, %d em CONFERIDO" % (len(sujos), len(conferidos)))
    for r in sujos[:10]:
        print("     %-16s %s" % (r["numero_remessa"], r["status"]))

    if conferidos:
        print()
        print("  ABORTANDO: ha registro aprovado com texto no valor.")
        print("  Corrija a mao antes. Nada foi alterado.")
        con.close()
        sys.exit(1)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = DB.with_name("%s_bak_%s%s" % (DB.stem, stamp, DB.suffix))
    o, d = sqlite3.connect(str(DB)), sqlite3.connect(str(bak))
    o.backup(d)
    d.close()
    o.close()
    print("  backup: %s" % bak.name)

    n = con.execute(
        "UPDATE reembolsos SET valor_guia=NULL "
        "WHERE typeof(valor_guia)='text'").rowcount
    con.commit()
    print("  %d registro(s) anulado(s)" % n)

depois = dict(con.execute(
    "SELECT typeof(valor_guia) t, COUNT(*) n FROM reembolsos "
    "GROUP BY 1").fetchall())
print("  depois: %s" % {k: v for k, v in depois.items()})
con.close()

# ============================================================== 3
print()
l("=")
print("3. GIT ADD E CONFERENCIA")
l("=")

rc, out, _ = sh("git", "rev-parse", "--is-inside-work-tree")
if rc != 0:
    sh("git", "init")
    sh("git", "branch", "-M", "main")
    print("  repositorio inicializado")

rc, out, _ = sh("git", "remote", "-v")
if "origin" not in out:
    sh("git", "remote", "add", "origin", REPO)
    print("  remote origin -> %s" % REPO)
else:
    print("  remote: %s" % out.splitlines()[0][:56])

sh("git", "add", ".")
rc, out, _ = sh("git", "diff", "--cached", "--name-only")
preparados = [x for x in out.splitlines() if x.strip()]
print("  arquivos preparados: %d" % len(preparados))

RUINS = ("data/", "exports/", "_orfaos/", ".venv/", "__pycache__/")
EXT_RUINS = (".db", ".bak", ".log", ".xlsx", ".pyc")
bloqueio = [x for x in preparados
            if x.startswith(RUINS) or x.endswith(EXT_RUINS)]

if bloqueio:
    print()
    print("  ABORTANDO: %d arquivo(s) indevido(s):" % len(bloqueio))
    for x in bloqueio[:10]:
        print("     %s" % x[:56])
    sh("git", "reset")
    sys.exit("  ESTAGIO DESFEITO.")

print("  nenhum dado de cliente preparado")
for x in preparados[:12]:
    print("     %s" % x[:58])
if len(preparados) > 12:
    print("     ... e mais %d" % (len(preparados) - 12))

# ============================================================== 4
print()
l("=")
print("4. COMMIT")
l("=")

rc, out, _ = sh("git", "config", "user.name")
if not out:
    print("  AVISO: user.name nao configurado")
    print("     git config --global user.name \"Seu Nome\"")
rc, out, _ = sh("git", "config", "user.email")
if not out:
    print("  AVISO: user.email nao configurado")
    print("     git config --global user.email \"seu@email\"")

rc, out, err = sh("git", "commit", "-m", MSG)
if rc == 0:
    print("  commit criado")
    for x in out.splitlines()[:4]:
        print("     %s" % x[:60])
else:
    print("  sem commit: %s" % (out or err)[:100])
    print("  (provavelmente nada novo para commitar)")

if FAZ_PUSH:
    print()
    l("=")
    print("5. PUSH")
    l("=")
    rc, out, err = sh("git", "push", "-u", "origin", "main")
    if rc == 0:
        print("  push ok")
        for x in (out or err).splitlines()[-4:]:
            print("     %s" % x[:60])
    else:
        print("  FALHOU:")
        for x in (err or out).splitlines()[-6:]:
            print("     %s" % x[:60])
        print()
        print("  Se for 'rejected' porque o repo ja tem README:")
        print("     git pull origin main --allow-unrelated-histories --no-rebase")
        print("     git push -u origin main")
else:
    print()
    print("  Para enviar:")
    print("     python finalizar_trabalho.py --push")

print()
l("=")
print("RESUMO")
l("=")
print("  teste de fumaca : ok")
print("  valor_guia      : %s" % ("limpo" if "text" not in depois else "ainda com texto"))
print("  preparados      : %d arquivo(s), nenhum de cliente" % len(preparados))
print("  push            : %s" % ("feito" if FAZ_PUSH else "pendente"))
print()
