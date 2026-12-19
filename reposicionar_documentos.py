"""Reposiciona os documentos no _detalhe. Aplica direto, com backup.

DIAGNOSTICO
  O bloco esta na linha 633, ANTES do botao Voltar, do titulo e dos
  metricos. Tres PDFs de pagina inteira ocupam o topo e empurram
  Voltar, Status, Formato, Score, Reembolso e o formulario para fora
  da vista. A tela parece outra.

O QUE FAZ
  Remove o bloco do topo e insere depois dos avisos, imediatamente
  antes de _form_campos(). Em expander aberto, tres colunas.

ORDEM FINAL
  Voltar -> titulo -> metricos -> avisos -> DOCUMENTOS -> formulario

NAO MUDA
  Nenhum outro trecho. So a posicao do bloco.

USO
  python reposicionar_documentos.py            # aplica
  python reposicionar_documentos.py --dry-run  # so mostra
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

SECO = "--dry-run" in sys.argv
ALVO = Path("main.py")
if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

ini = next((k for k, l in enumerate(linhas) if l.startswith("def _detalhe(")), None)
if ini is None:
    sys.exit("def _detalhe nao encontrado")

fim = len(linhas)
for k in range(ini + 1, len(linhas)):
    if re.match(r"^def \w+\(", linhas[k]):
        fim = k
        break

marca = next((k for k in range(ini, fim) if "mostrar_documentos(remessa" in linhas[k]), None)
if marca is None:
    sys.exit("bloco nao encontrado em _detalhe")

ini_b = marca
while ini_b > ini and linhas[ini_b].strip() != "try:":
    ini_b -= 1
if ini_b > ini and linhas[ini_b - 1].strip().startswith("#"):
    ini_b -= 1
fim_b = marca
while fim_b < fim and "Visualizador indisponivel" not in linhas[fim_b]:
    fim_b += 1
while fim_b + 1 < fim and not linhas[fim_b + 1].strip():
    fim_b += 1

print("=" * 74)
print("BLOCO ATUAL  (linhas %d-%d)" % (ini_b + 1, fim_b + 1))
print("=" * 74)
for k in range(ini_b, fim_b + 1):
    print("  %4d | %s" % (k + 1, linhas[k][:88]))

dest = next((k for k in range(ini, fim)
             if linhas[k].strip().startswith("_form_campos(remessa")), None)
if dest is None:
    sys.exit("_form_campos nao encontrado em _detalhe")
if ini_b < dest <= fim_b:
    sys.exit("bloco ja esta no destino. Nada a fazer.")

print()
print("DESTINO: antes da linha %d -> %s" % (dest + 1, linhas[dest].strip()[:64]))

BLOCO = [
    "    # Documentos originais: confere o campo contra o PDF sem sair da tela.",
    "    try:",
    "        from visualizador import mostrar_documentos",
    "",
    '        with st.expander("Documentos originais da remessa", expanded=True):',
    "            mostrar_documentos(remessa, colunas=3, zoom=1.0)",
    "    except Exception as _e:",
    '        st.warning("Visualizador indisponivel: %s" % _e)',
    "",
]

sem = linhas[:ini_b] + linhas[fim_b + 1:]
novas = sem[:dest - (fim_b - ini_b + 1)] + BLOCO + sem[dest - (fim_b - ini_b + 1):]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("_detalhe DEPOIS")
print("=" * 74)
for k in range(ini, min(len(novas), ini + 42)):
    print("  %4d | %s" % (k + 1, novas[k][:88]))

if SECO:
    print()
    print("dry-run: nada gravado.")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_docs_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
