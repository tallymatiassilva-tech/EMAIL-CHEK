"""Retoma as pendencias com o estado REAL dos arquivos hoje.

POR QUE
  O pendencias_em_ordem.py usou um traceback de 15/12. O main.py mudou:
  a linha 947 esta em branco e def _dashboard() esta na 949. Nenhuma soma
  no padrao antigo foi encontrada.

FAZ
  1. mostra o _dashboard de hoje e testa se o TypeError persiste
  2. localiza o seletor de telas por constante, nao por literal
  3. mede o dado sujo em valor_guia (coluna e REAL, mas tem texto)
  4. completa o .gitignore com *.bak e *.log, e re-verifica o git

GRAVA APENAS O .gitignore, com backup. Nada mais e alterado.
NAO commita e NAO faz push.
"""
import ast
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def l(c="-", n=68):
    print(c * n)


def sh(*cmd, timeout=120):
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except Exception as e:
        return 1, "", str(e)


# ================================================================ 1
print()
l("=")
print("1. _dashboard HOJE")
l("=")

Ptxt = Path("main.py").read_text(encoding="utf-8-sig")
arv = ast.parse(Ptxt)
linhas = Ptxt.splitlines()

fn = None
for n in ast.walk(arv):
    if isinstance(n, ast.FunctionDef) and n.name == "_dashboard":
        fn = n
        break

if fn is None:
    print("  _dashboard NAO existe em main.py")
    print("  funcoes de tela presentes:")
    for n in ast.walk(arv):
        if isinstance(n, ast.FunctionDef) and n.name.startswith("_"):
            if any(k in n.name for k in ("tela", "dash", "stat", "layout")):
                print("     %s (linha %d)" % (n.name, n.lineno))
else:
    seg = ast.get_source_segment(Ptxt, fn) or ""
    ls = seg.splitlines()
    print("  linhas %d-%d (%d linhas)" % (fn.lineno, fn.end_lineno, len(ls)))
    print()
    for i, ln in enumerate(ls[:42], fn.lineno):
        print("  %4d | %s" % (i, ln[:62]))
    if len(ls) > 42:
        print("  ... %d linhas a mais" % (len(ls) - 42))

    chama_sum = [n for n in ast.walk(fn)
                 if isinstance(n, ast.Call)
                 and getattr(n.func, "id", "") == "sum"]
    print()
    print("  chamadas a sum() dentro de _dashboard: %d" % len(chama_sum))
    for c in chama_sum:
        print("     linha %d | %s" % (c.lineno, linhas[c.lineno - 1].strip()[:58]))

print()
print("  helper _num no main.py: %s" % ("SIM" if "def _num(" in Ptxt else "NAO"))

print()
print("  TESTE ISOLADO de main._dashboard:")
tmp = Path(tempfile.mkdtemp())
b1 = tmp / "bloco.py"
b1.write_text("import streamlit as st\nimport main\nmain._dashboard()\n",
              encoding="utf-8")
b2 = tmp / "exec.py"
b2.write_text(
    "from streamlit.testing.v1 import AppTest\n"
    "a = AppTest.from_file(%r, default_timeout=240)\n"
    "a.run()\n"
    "e = list(a.exception)\n"
    "print('EXCECOES', len(e))\n"
    "for x in e:\n"
    "    print('TIPO', getattr(x, 'type', '?'))\n"
    "    print('MSG', str(getattr(x, 'message', x))[:180])\n"
    "    for ln in str(getattr(x, 'stack_trace', '')).splitlines():\n"
    "        if 'main.py' in ln or 'registro' in ln:\n"
    "            print('AT', ln.strip()[:80])\n" % str(b1), encoding="utf-8")
rc, out, err = sh(sys.executable, str(b2), timeout=300)
for x in out.splitlines():
    print("     %s" % x)
if rc != 0:
    for x in err.splitlines()[-5:]:
        print("     %s" % x[:66])
for f in (b1, b2):
    try:
        f.unlink()
    except Exception:
        pass
try:
    tmp.rmdir()
except Exception:
    pass

# ================================================================ 2
print()
l("=")
print("2. SELETOR DE TELAS")
l("=")

print("  widgets de escolha no main.py:")
for i, ln in enumerate(linhas, 1):
    if re.search(r"\b(radio|pills|segmented_control|selectbox)\s*\(", ln):
        print("     %4d | %s" % (i, ln.strip()[:58]))

print()
print("  linhas que citam as opcoes de tela:")
marc = 0
for i, ln in enumerate(linhas, 1):
    if ("Entrada" in ln and "Baixas" in ln) or \
       ("Entrada" in ln and "Consulta" in ln) or \
       ("Manuten" in ln and "Baixas" in ln):
        print("     %4d | %s" % (i, ln.strip()[:58]))
        marc += 1
if not marc:
    print("     nenhuma linha tem as opcoes juntas: vem de constante externa")

print()
print("  definicoes de constante com essas palavras:")
for i, ln in enumerate(linhas, 1):
    if re.match(r"^[A-Z_]{3,}\s*=", ln) and \
       any(k in ln for k in ("Entrada", "Consulta", "Baixas", "Penden")):
        print("     %4d | %s" % (i, ln.strip()[:58]))

# ================================================================ 3
print()
l("=")
print("3. DADO SUJO EM valor_guia")
l("=")

DB = None
try:
    import config
    v = getattr(config, "DB_PATH", None)
    if v and Path(str(v)).is_file():
        DB = Path(str(v))
except Exception:
    pass

if DB is None:
    print("  banco nao localizado pelo config")
else:
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        print("  schema de valor_guia: REAL (database.py:62)")
        print()
        print("  tipo armazenado (typeof) na coluna:")
        for t, q in con.execute(
                "SELECT typeof(valor_guia), COUNT(*) FROM reembolsos "
                "GROUP BY 1 ORDER BY 2 DESC"):
            print("     %-10s %d" % (t, q))

        print()
        print("  registros com TEXTO em valor_guia:")
        rows = con.execute(
            "SELECT numero_remessa, status, valor_guia FROM reembolsos "
            "WHERE typeof(valor_guia)='text' LIMIT 12").fetchall()
        if not rows:
            print("     nenhum: a coluna esta limpa hoje")
        for nr, st, vg in rows:
            print("     %-16s %-20s %r" % (str(nr)[:16], str(st)[:20], vg))
        n = con.execute(
            "SELECT COUNT(*) FROM reembolsos "
            "WHERE typeof(valor_guia)='text'").fetchone()[0]
        print("     total com texto: %d" % n)

        nulos = con.execute(
            "SELECT COUNT(*) FROM reembolsos "
            "WHERE valor_guia IS NULL").fetchone()[0]
        print("     total NULL     : %d" % nulos)
    finally:
        con.close()

print()
print("  onde o painel monta o dataframe:")
for nome in ("registro.py", "dashboard.py"):
    p = Path(nome)
    if not p.is_file():
        continue
    t = p.read_text(encoding="utf-8-sig")
    achou = [(i, ln.strip()) for i, ln in enumerate(t.splitlines(), 1)
             if "st.dataframe" in ln or "valor_guia" in ln]
    if achou:
        print("     %s:" % nome)
        for i, ln in achou[:8]:
            print("        %4d | %s" % (i, ln[:56]))

# ================================================================ 4
print()
l("=")
print("4. .GITIGNORE E GIT")
l("=")

EXTRA = """
# backups e logs: nao versionar
*.bak
*.bak_*
*.log
"""
gi = Path(".gitignore")
if gi.is_file():
    atual = gi.read_text(encoding="utf-8-sig")
    faltam = [p for p in ("*.bak", "*.bak_*", "*.log") if p not in atual]
    if faltam:
        bak = gi.with_name(".gitignore.bak")
        shutil.copy2(gi, bak)
        gi.write_text(atual.rstrip() + "\n" + EXTRA, encoding="utf-8")
        print("  .gitignore COMPLETADO com: %s" % ", ".join(faltam))
        print("  backup: %s" % bak.name)
    else:
        print("  .gitignore ja cobre *.bak, *.bak_* e *.log")
else:
    gi.write_text("data/\nexports/\n_orfaos/\n*.db\n" + EXTRA, encoding="utf-8")
    print("  .gitignore criado")

# re-verificacao
restantes = []
for p in Path(".").rglob("*"):
    if not p.is_file() or ".git" in p.parts:
        continue
    if set(p.parts) & {"data", "exports", "_orfaos", ".venv", "venv",
                       "__pycache__", "_teste", "telas"}:
        continue
    s = p.suffix.lower()
    if s in {".db", ".sqlite", ".bak", ".log", ".xlsx"} or ".bak_" in p.name:
        restantes.append(p)

print()
print("  arquivos sensiveis fora das pastas ignoradas: %d" % len(restantes))
for p in restantes[:10]:
    print("     %s" % str(p)[:58])
if not restantes:
    print("     nenhum: o .gitignore agora cobre tudo")

print()
print("  git check-ignore (amostras):")
for amostra in ("carga.log", "config_antes_reverter.bak", "data/"):
    rc, out, _ = sh("git", "check-ignore", "-v", amostra)
    print("     %-28s %s" % (amostra, "ignorado" if rc == 0 else "NAO ignorado"))

print()
print("  pendencias de codigo continuam abertas: NAO e hora de commit.")
print("  Primeiro corrija o _dashboard pelo resultado do passo 1.")
print()
print("fim. so o .gitignore foi alterado, com backup.")
