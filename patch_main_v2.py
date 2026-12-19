"""Documentos originais no main.py - a tela que roda. v2

CORRIGE DA v1
  A v1 inseriu o bloco dentro de "if guardado is None:". Essa condicao
  so vale antes do primeiro clique em "Carregar texto dos PDFs". Depois
  dele o documento sumiria da tela. Agora o bloco entra no topo da
  funcao, antes de ler o session_state, e aparece sempre.

ONDE ENTRA
  inicio de _texto_pdfs(), antes de
  "guardado = st.session_state.textos.get(remessa)".

NAO MUDA
  pipeline, banco, export, conciliacao, o botao Carregar texto, o
  painel de correcoes. So acrescenta a exibicao.

USO
  python patch_main_v2.py            # so diagnostica
  python patch_main_v2.py --aplicar  # grava, com backup
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
ANCORA = "guardado = st.session_state.textos.get(remessa)"

if not ALVO.is_file():
    sys.exit("main.py nao encontrado nesta pasta")

original = ALVO.read_text(encoding="utf-8-sig")
linhas = original.splitlines()

if "mostrar_documentos(" in original:
    print("main.py JA chama mostrar_documentos.")
    print("Se a tela nao mostra, reinicie o servidor:")
    print("  Ctrl+C  e  streamlit run main.py")
    raise SystemExit(0)

alvo = next((k for k, l in enumerate(linhas) if ANCORA in l), None)
if alvo is None:
    sys.exit("ancora nao encontrada: %s" % ANCORA)

ini = next((k for k in range(alvo, -1, -1) if re.match(r"^def\s+\w+\(", linhas[k])), None)
if ini is None:
    sys.exit("def da funcao nao localizada")

print("=" * 78)
print("1. ONDE A FUNCAO E CHAMADA")
print("=" * 78)
nome_fn = re.match(r"^def\s+(\w+)\(", linhas[ini]).group(1)
for k, l in enumerate(linhas):
    if nome_fn + "(" in l and k != ini:
        print("  %4d | %s" % (k + 1, l.strip()[:88]))
    if k == ini:
        continue
if not any(nome_fn + "(" in l for k, l in enumerate(linhas) if k != ini):
    print("  (nenhuma chamada encontrada)")

print()
print("=" * 78)
print("2. TRECHO ATUAL  (linhas %d-%d)" % (ini + 1, ini + 8))
print("=" * 78)
for k in range(ini, min(len(linhas), ini + 8)):
    marca = ">>" if k == alvo else "  "
    print("%s %4d | %s" % (marca, k + 1, linhas[k][:96]))

ind = " " * (len(linhas[alvo]) - len(linhas[alvo].lstrip()))

BLOCO = [
    ind + "# Documentos originais: confere o campo contra o PDF sem sair da tela.",
    ind + "try:",
    ind + "    from visualizador import mostrar_documentos",
    ind + "",
    ind + "    mostrar_documentos(remessa, colunas=1, zoom=1.0)",
    ind + "except Exception as _e:",
    ind + '    st.warning("Visualizador indisponivel: %s" % _e)',
    ind + "",
]

novo = "\n".join(linhas[:alvo] + BLOCO + linhas[alvo:])
if original.endswith("\n"):
    novo += "\n"

print()
print("=" * 78)
print("3. DEPOIS  (o bloco fica em _texto_pdfs(remessa), topo, fora do if guardado)")
print("=" * 78)
novas = novo.splitlines()
for k in range(ini, min(len(novas), ini + 16)):
    print("   %4d | %s" % (k + 1, novas[k][:96]))

print()
print("  caracteres: %d -> %d" % (len(original), len(novo)))

vis = Path("visualizador.py")
print()
if vis.is_file() and "def mostrar_documentos" in vis.read_text(encoding="utf-8-sig"):
    print("  visualizador.py: ok")
else:
    print("  !! visualizador.py ausente ou sem mostrar_documentos()")

if not APLICAR:
    print()
    print("Nada gravado. Para aplicar:")
    print("  python patch_main_v2.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print()
print("REINICIE o servidor: Ctrl+C e depois")
print("  streamlit run main.py")
