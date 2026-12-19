"""Normaliza a posicao dos documentos no _detalhe. v9

O PROBLEMA
  O bloco de documentos esta na linha 633, ANTES do botao Voltar, do
  titulo e dos metricos. Ao abrir a remessa, tres PDFs ocupam o topo e
  empurram tudo para fora da vista - a tela parece outra.

O QUE FAZ
  1. Remove QUALQUER bloco que contenha mostrar_documentos dentro de
     _detalhe (nao importa a versao anterior).
  2. Insere um unico bloco, depois dos avisos, antes do formulario.
  3. Mostra a ordem final dos elementos.

IDEMPOTENTE
  Rodar duas vezes da o mesmo resultado. Nao duplica.

NAO TOCA
  pipeline, banco, formulario, botoes, export, visualizador.py.

USO
  python normalizar_tela.py            # aplica
  python normalizar_tela.py --dry-run  # so mostra
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

DRY = "--dry-run" in sys.argv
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

print("=" * 74)
print("1. ANTES")
print("=" * 74)
for k in range(ini, fim):
    if "mostrar_documentos" in linhas[k]:
        print("  %4d | %s" % (k + 1, linhas[k].strip()[:80]))

# --- remove todos os blocos ---
ls = list(linhas)
removidas = 0
while True:
    k = next((j for j in range(ini, len(ls)) if "mostrar_documentos" in ls[j]), None)
    if k is None:
        break
    a = k
    while a > 0 and ls[a].strip() != "try:" and k - a < 8:
        a -= 1
    if a > 0 and ls[a - 1].strip().startswith("#"):
        a -= 1
    b = k
    while b < len(ls) - 1 and "Visualizador indisponivel" not in ls[b]:
        b += 1
    if b + 1 < len(ls) and not ls[b + 1].strip():
        b += 1
    del ls[a:b + 1]
    removidas += 1

print()
print("  blocos removidos: %d" % removidas)

# --- novo ponto de insercao ---
idx_form = next((k for k in range(ini, len(ls)) if "_form_campos(remessa" in ls[k]), None)
if idx_form is None:
    sys.exit("_form_campos nao encontrado em _detalhe")

pos = idx_form
for k in range(idx_form - 1, ini, -1):
    if ls[k].strip() == "st.divider()":
        pos = k
        break

BLOCO = [
    "    st.divider()",
    '    with st.expander("Documentos originais da remessa", expanded=True):',
    "        try:",
    "            from visualizador import mostrar_documentos",
    "",
    "            mostrar_documentos(remessa, colunas=3, zoom=1.0)",
    "        except Exception as _e:",
    '            st.warning("Visualizador indisponivel: %s" % _e)',
    "",
]

novas = ls[:pos] + BLOCO + ls[pos:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("2. ORDEM FINAL DOS ELEMENTOS  (_detalhe)")
print("=" * 74)
ini2 = next((k for k, l in enumerate(novas) if l.startswith("def _detalhe(")), None)
fim2 = len(novas)
for k in range(ini2 + 1, len(novas)):
    if re.match(r"^def \w+\(", novas[k]):
        fim2 = k
        break
for k in range(ini2, fim2):
    s = novas[k].strip()
    if not s or s.startswith("#"):
        continue
    ind = len(novas[k]) - len(novas[k].lstrip())
    if ind <= 8 and (s.startswith("st.") or s.startswith("_")):
        print("  %4d | %s%s" % (k + 1, "    " * (ind // 4), s[:64]))

print()
print("=" * 74)
print("3. DENTRO DO EXPANDER")
print("=" * 74)
for k in range(pos, min(len(novas), pos + len(BLOCO))):
    print("  %4d | %s" % (k + 1, novas[k][:76]))

print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

v = Path("visualizador.py")
if v.is_file():
    t = v.read_text(encoding="utf-8-sig")
    print()
    print("  visualizador.py: abas de texto = %s"
          % ("sim" if "Texto do arquivo" in t else "nao (rode o v8 antes)"))
    print("  visualizador.py: aceita colunas = %s"
          % ("sim" if "colunas" in t else "NAO"))

if DRY:
    print()
    print("dry-run: nada gravado.")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_norm_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
