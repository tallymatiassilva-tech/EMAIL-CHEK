"""Documentos originais no _detalhe do main.py - lugar definitivo. v3

POR QUE AQUI E NAO NO _texto_pdfs
  _texto_pdfs so desenha quando st.session_state.textos nao tem a
  remessa. Depois do primeiro clique em "Carregar texto dos PDFs"
  ela passa a so exibir o texto guardado, e um visualizador colocado
  la dentro sumiria da tela.
  _detalhe desenha sempre. Inserir antes da chamada _texto_pdfs(remessa)
  garante que o documento aparece em toda renderizacao.

O QUE FAZ
  - Insere o visualizador dentro de _detalhe, imediatamente antes de
    "_texto_pdfs(remessa)".
  - Nao altera o bloco de texto, os campos, os botoes, o pipeline,
    o banco nem o export.
  - Backup automatico em main.py.bak_<timestamp>.

USO
  python patch_main_v3.py              # aplica
  python patch_main_v3.py --dry-run    # so mostra o diff
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

SECO = "--dry-run" in sys.argv
ALVO = Path("main.py")

if not ALVO.is_file():
    sys.exit("main.py nao encontrado nesta pasta")

vis = Path("visualizador.py")
if not vis.is_file() or "def mostrar_documentos" not in vis.read_text(encoding="utf-8-sig"):
    sys.exit("visualizador.py ausente ou sem mostrar_documentos(). Crie antes.")

original = ALVO.read_text(encoding="utf-8-sig")
linhas = original.splitlines()

if "mostrar_documentos(" in original:
    sys.exit(
        "main.py ja contem mostrar_documentos. Se foi a v2, ela esta no\n"
        "lugar errado. Restaure o backup antes:\n"
        "  Get-ChildItem main.py.bak_* | Sort-Object LastWriteTime | Select -Last 1\n"
        "  Copy-Item <arquivo> main.py -Force"
    )

ini = next((k for k, l in enumerate(linhas) if re.match(r"^def _detalhe\(", l)), None)
if ini is None:
    sys.exit("def _detalhe nao encontrado")

fim = next((k for k in range(ini + 1, len(linhas))
            if re.match(r"^def ", linhas[k])), len(linhas))

alvo = next((k for k in range(ini, fim) if "_texto_pdfs(remessa)" in linhas[k]), None)
if alvo is None:
    sys.exit("chamada _texto_pdfs(remessa) nao encontrada dentro de _detalhe")

print("=" * 78)
print("CORPO DE _detalhe  (linhas %d-%d)" % (ini + 1, fim))
print("=" * 78)
for k in range(ini, fim):
    marca = ">>" if k == alvo else "  "
    print("%s %4d | %s" % (marca, k + 1, linhas[k][:94]))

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
print("DEPOIS")
print("=" * 78)
novas = novo.splitlines()
for k in range(max(ini, alvo - 4), min(len(novas), alvo + len(BLOCO) + 4)):
    print("   %4d | %s" % (k + 1, novas[k][:94]))

print()
print("  caracteres: %d -> %d" % (len(original), len(novo)))

if SECO:
    print()
    print("dry-run: nada gravado.")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print()
print("Reinicie o servidor:  Ctrl+C  e  streamlit run main.py")
