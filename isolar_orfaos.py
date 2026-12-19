"""Move os dois modulos orfaos e quebrados para _orfaos/.

POR QUE
  abas_lotes.py e reprocessar_lotes.py:
    - tem a linha 1 com "@'" e o fim truncado ("'@ | Set-Content -En")
    - o here-string do PowerShell foi colado sem fechar, e o conteudo
      Python ficou pela metade
    - NINGUEM importa os dois (verificado)
    - criar_abas_lotes ja existe em conciliar_lotes.py, que e o modulo
      usado por export_excel.py e patch_pagamento_excel.py

  Sao duplicatas quebradas. Consertar nao vale o esforco: reescrever o
  fim de um arquivo truncado exige saber o que foi perdido.

O QUE FAZ
  1. mostra as ultimas linhas de cada arquivo, provando o truncamento
  2. confirma que sao orfaos antes de mover
  3. move para _orfaos/ (nao apaga)
  4. acrescenta _orfaos/ ao .gitignore

USO
  python isolar_orfaos.py            # mostra
  python isolar_orfaos.py --aplicar  # move
"""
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


def l(c="-", n=72):
    print(c * n)


print()
l("=")
print("1. O TRUNCAMENTO, PROVADO")
l("=")

for nome in ALVOS:
    p = Path(nome)
    print()
    if not p.is_file():
        print("  %s: nao existe" % nome)
        continue
    linhas = p.read_text(encoding="utf-8-sig").splitlines()
    print("  %s  (%d linhas)" % (nome, len(linhas)))
    print("  ultimas 8 linhas:")
    for ln in linhas[-8:]:
        print("     | %s" % ln[:66])
    if "'@" in linhas[-1] or "Set-Content" in linhas[-1]:
        print("     ^ fim truncado: here-string nao fechou")
    if not linhas[-1].rstrip().endswith((")", ":", '"""', "'", '"', "")):
        print("     ^ a ultima linha nao parece codigo Python completo")

print()
l("=")
print("2. CONFIRMACAO DE ORFAO")
l("=")

ok = True
for nome in ALVOS:
    stem = Path(nome).stem
    importadores = []
    for py in sorted(Path(".").glob("*.py")):
        if py.name == nome or py.name in ("isolar_orfaos.py",
                                          "ver_lotes.py",
                                          "consertar_wrapper.py"):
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
        print("  %-24s IMPORTADO por %s" % (nome, ", ".join(importadores)))
        ok = False
    else:
        print("  %-24s orfao confirmado" % nome)

if not ok:
    print()
    print("  Ha importadores. NAO mova. Rode ver_consulta.py e me envie o")
    print("  resultado, porque o conserto passa a ser obrigatorio.")
    raise SystemExit(1)

print()
print("  criar_abas_lotes existe em conciliar_lotes.py: %s"
      % ("SIM" if "def criar_abas_lotes" in
         Path("conciliar_lotes.py").read_text(encoding="utf-8-sig")
         else "NAO"))

print()
l("=")
print("3. MOVER")
l("=")

if not APLICAR:
    print("  dry-run. Para mover:")
    print("     python isolar_orfaos.py --aplicar")
    print()
    print("  Os arquivos vao para _orfaos/, nao sao apagados.")
    raise SystemExit(0)

destino = Path("_orfaos")
destino.mkdir(exist_ok=True)
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

for nome in ALVOS:
    p = Path(nome)
    if not p.is_file():
        continue
    alvo = destino / nome
    if alvo.exists():
        alvo = destino / ("%s_%s" % (stamp, nome))
    shutil.move(str(p), str(alvo))
    print("  MOVIDO %s -> %s" % (nome, alvo))

gi = Path(".gitignore")
if gi.is_file():
    txt = gi.read_text(encoding="utf-8-sig")
    if "_orfaos/" not in txt:
        gi.write_text(txt.rstrip() + "\n\n# arquivos quebrados, isolados\n_orfaos/\n",
                      encoding="utf-8")
        print("  .gitignore: _orfaos/ adicionado")
    else:
        print("  .gitignore: ja cobre _orfaos/")
else:
    gi.write_text("_orfaos/\n", encoding="utf-8")
    print("  .gitignore criado com _orfaos/")

print()
print("Feito. Agora a sintaxe deve passar em 442 de 442 arquivos.")
