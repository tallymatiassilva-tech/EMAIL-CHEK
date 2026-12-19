"""Remove o wrapper de here-string do PowerShell da linha 1 dos .py.

CAUSA
  Os dois arquivos comecam com a linha "@'" e provavelmente terminam com
  "'@". E o wrapper do here-string do PowerShell, salvo junto por engano
  quando o conteudo foi escrito no arquivo. O Python le "@'" como string
  aberta e falha: unterminated string literal.

O CONTEUDO ESTA INTEGRO
  abas_lotes.py        237 linhas, docstring completa
  reprocessar_lotes.py 231 linhas, docstring completa
  Nada foi perdido: basta remover a primeira e a ultima linha.

TAMBEM INFORMA
  quem importa esses modulos. Se ninguem importa, sao orfaos e o conserto
  e opcional.

USO
  python consertar_wrapper.py            # mostra
  python consertar_wrapper.py --aplicar  # grava, com backup
"""
import ast
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
ALVOS = ["abas_lotes.py", "reprocessar_lotes.py"]
ABRE = ("@'", '@"')
FECHA = ("'@", '"@')


def l(c="-", n=72):
    print(c * n)


print()
l("=")
print("1. ORFAOS?")
l("=")
for nome in ALVOS:
    if not Path(nome).is_file():
        print("  %-24s ausente" % nome)
        continue
    stem = Path(nome).stem
    importadores = []
    for py in sorted(Path(".").glob("*.py")):
        if py.name == nome:
            continue
        try:
            txt = py.read_text(encoding="utf-8-sig")
        except Exception:
            continue
        for ln in txt.splitlines():
            s = ln.strip()
            if s.startswith("import %s" % stem) or \
               s.startswith("from %s " % stem):
                importadores.append(py.name)
                break
    if importadores:
        print("  %-24s importado por: %s" % (nome, ", ".join(importadores)))
    else:
        print("  %-24s ORFAO: ninguem importa" % nome)

print()
l("=")
print("2. CONSERTO")
l("=")

planos = []
for nome in ALVOS:
    p = Path(nome)
    print()
    if not p.is_file():
        print("  %s: ausente" % nome)
        continue

    bruto = p.read_bytes()
    texto = bruto.decode("utf-8-sig")
    linhas = texto.splitlines()
    if not linhas:
        print("  %s: vazio" % nome)
        continue

    print("  %s  (%d linhas)" % (nome, len(linhas)))
    print("     antes  | linha 1 : %r" % linhas[0][:40])
    print("     antes  | ultima  : %r" % linhas[-1][:40])

    mexeu = False
    if linhas[0].strip() in ABRE:
        linhas = linhas[1:]
        mexeu = True
        print("     remove | linha 1 (@' do PowerShell)")
    else:
        print("     linha 1 ja esta limpa")

    if linhas and linhas[-1].strip() in FECHA:
        linhas = linhas[:-1]
        mexeu = True
        print("     remove | ultima ('@ do PowerShell)")
    else:
        print("     ultima ja esta limpa")

    if not mexeu:
        print("     nada a fazer")
        continue

    novo = "\n".join(linhas)
    if texto.endswith("\n"):
        novo += "\n"

    print("     depois | linhas : %d" % len(linhas))
    print("     depois | linha 1: %r" % linhas[0][:40])

    try:
        ast.parse(novo)
        print("     sintaxe: ok")
    except SyntaxError as e:
        print("     sintaxe: ERRO linha %s -> %s" % (e.lineno, e.msg))
        print("     NAO GRAVADO neste arquivo")
        continue

    planos.append((p, novo))

print()
l("=")
print("3. RESUMO")
l("=")
for p, novo in planos:
    print("  %-24s %d linhas prontas" % (p.name, len(novo.splitlines())))

if not planos:
    print("  nada a gravar")
    raise SystemExit(0)

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python consertar_wrapper.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
for p, novo in planos:
    bak = p.with_suffix(".py.bak_wrap_%s" % stamp)
    shutil.copy2(p, bak)
    p.write_text(novo, encoding="utf-8")
    print()
    print("GRAVADO %s  backup: %s" % (p.name, bak.name))

print()
print("Agora os dois modulos importam. Teste:")
print("  python -c \"import abas_lotes, reprocessar_lotes; print('import ok')\"")
