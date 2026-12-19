"""Diagnostica os dois arquivos com sintaxe quebrada. Somente leitura.

CAUSA DA TELA DE CONSULTA QUEBRADA
  abas_lotes.py e reprocessar_lotes.py tem a linha 1 truncada:
  "unterminated string literal". Se a aba Consulta importa abas_lotes,
  a montagem da aba falha e o Streamlit mostra erro no lugar da tela.

RESPONDE
  1. o que sobrou da linha 1 de cada arquivo (conteudo cru e repr)
  2. existe backup para restaurar
  3. quem importa esses modulos
  4. qual e o traceback real do import

NAO ALTERA NADA.
"""
import ast
import importlib
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

QUEBRADOS = ["abas_lotes.py", "reprocessar_lotes.py"]


def l(c="-", n=72):
    print(c * n)


# ================================================================ 1
print()
l("=")
print("1. O QUE SOBROU DE CADA ARQUIVO")
l("=")

for nome in QUEBRADOS:
    p = Path(nome)
    print()
    if not p.is_file():
        print("  %s: NAO EXISTE" % nome)
        continue
    bruto = p.read_bytes()
    print("  %s  (%d bytes)" % (nome, len(bruto)))
    print("  primeiros 40 bytes em repr:")
    print("     %r" % bruto[:40])
    print()
    texto = bruto.decode("utf-8", errors="replace")
    linhas = texto.splitlines()
    print("  total de linhas: %d" % len(linhas))
    print("  primeiras 6 linhas:")
    for i, ln in enumerate(linhas[:6], 1):
        print("     %2d | %r" % (i, ln[:70]))
    # tenta achar onde a sintaxe quebra
    try:
        ast.parse(texto)
        print("  sintaxe: ok agora (?!), mudou desde o diagnostico")
    except SyntaxError as e:
        print("  sintaxe: ERRO linha %s -> %s" % (e.lineno, e.msg))

# ================================================================ 2
print()
l("=")
print("2. BACKUPS DISPONIVEIS")
l("=")

for nome in QUEBRADOS:
    base = Path(nome).stem
    baks = sorted(Path(".").glob(base + ".py.bak*"),
                  key=lambda x: x.stat().st_mtime, reverse=True)
    if not baks:
        print("  %-24s nenhum backup" % nome)
        continue
    print("  %-24s %d backup(s):" % (nome, len(baks)))
    for b in baks[:5]:
        ok = "sintaxe ok"
        try:
            ast.parse(b.read_text(encoding="utf-8-sig"))
        except SyntaxError as e:
            ok = "quebrado (linha %s)" % e.lineno
        except Exception:
            ok = "ilegivel"
        print("     %-42s %s" % (b.name[:42], ok))

# ================================================================ 3
print()
l("=")
print("3. QUEM DEPENDE DESSES MODULOS")
l("=")

alvos = ["abas_lotes", "reprocessar_lotes"]
for py in sorted(Path(".").glob("*.py")):
    if py.name in QUEBRADOS:
        continue
    try:
        txt = py.read_text(encoding="utf-8-sig")
    except Exception:
        continue
    achados = [a for a in alvos if a in txt]
    if not achados:
        continue
    print("  %s:" % py.name)
    for i, ln in enumerate(txt.splitlines(), 1):
        if any(a in ln for a in alvos):
            print("     %4d | %s" % (i, ln.strip()[:66]))

# ================================================================ 4
print()
l("=")
print("4. TRACEBACK REAL DO IMPORT")
l("=")

for mod in ("abas_lotes", "reprocessar_lotes"):
    print()
    print("  import %s:" % mod)
    r = subprocess.run(
        [sys.executable, "-c",
         "import %s; print('  ok, importou')" % mod],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0:
        print("     ok")
        continue
    linhas = (r.stderr or "").strip().splitlines()
    for ln in linhas[-6:]:
        print("     %s" % ln[:70])

# ================================================================ 5
print()
l("=")
print("5. main.py CARREGA abas_lotes?")
l("=")

mp = Path("main.py")
if mp.is_file():
    txt = mp.read_text(encoding="utf-8-sig")
    for i, ln in enumerate(txt.splitlines(), 1):
        if "abas_lotes" in ln or "reprocessar_lotes" in ln:
            print("  %4d | %s" % (i, ln.strip()[:68]))
    if "abas_lotes" not in txt:
        print("  main.py NAO menciona abas_lotes")
        print("  -> a tela de consulta quebrada tem outra causa, ver secao 4")
else:
    print("  main.py nao encontrado")

print()
l("=")
print("6. PLANO")
l("=")
print("  Se a secao 2 listar backup com 'sintaxe ok':")
print("     restaurar o backup resolve, e o erro de sintaxe some.")
print()
print("  Se nao houver backup:")
print("     os dois arquivos precisam ser reescritos. Nesse caso, o")
print("     caminho seguro e isolar o import para a aba Consulta voltar")
print("     a funcionar, e depois recriar os arquivos com o conteudo certo.")
print()
print("fim. nada foi alterado.")
