"""Insere o visualizador de documentos no main.py (a tela que roda).

POR QUE
  Os patches anteriores foram para tela_revisar.py, que nao e a tela
  exibida. Os rotulos "Data do reembolso", "Reprocessar" e "Texto dos
  PDFs" estao no main.py.

COMO
  Acha a funcao que contem o bloco "Texto dos PDFs" e insere o
  visualizador logo antes dele, na mesma indentacao. O bloco antigo
  continua intacto.

USO
  python patch_main_visualizador.py            # so diagnostica
  python patch_main_visualizador.py --aplicar  # grava, com backup
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
ANCORA = 'st.subheader("Texto dos PDFs")'

if not ALVO.is_file():
    sys.exit("main.py nao encontrado nesta pasta")

original = ALVO.read_text(encoding="utf-8-sig")
linhas = original.splitlines()

print("=" * 78)
print("1. EM QUAL ARQUIVO ESTA CADA TELA")
print("=" * 78)
for nome in ("app.py", "main.py", "tela_revisar.py"):
    p = Path(nome)
    if not p.is_file():
        print("  %-18s nao existe" % nome)
        continue
    t = p.read_text(encoding="utf-8-sig", errors="ignore")
    stt = p.stat()
    marcas = []
    if "mostrar_documentos" in t:
        marcas.append("JA TEM visualizador")
    if "Texto dos PDFs" in t:
        marcas.append("TEM 'Texto dos PDFs'")
    print("  %-18s %6d bytes  %s  %s" % (
        nome, stt.st_size,
        datetime.fromtimestamp(stt.st_mtime).strftime("%d/%m %H:%M"),
        " | ".join(marcas) or "-"))

print()
print("=" * 78)
print("2. A FUNCAO QUE MONTA A TELA DE DETALHE")
print("=" * 78)

if "mostrar_documentos(" in original:
    print("  main.py JA chama mostrar_documentos.")
    print("  Se a tela nao mostra, reinicie o servidor: Ctrl+C e")
    print("  'streamlit run main.py' de novo.")
    raise SystemExit(0)

alvo = next((k for k, l in enumerate(linhas) if ANCORA in l), None)
if alvo is None:
    raise SystemExit("  '%s' nao encontrado no main.py" % ANCORA)

# def da funcao que contem o bloco
ini = next((k for k in range(alvo, -1, -1) if re.match(r"^def\s+\w+\(", linhas[k])), None)
if ini is None:
    raise SystemExit("  def da funcao nao localizado acima da ancora")

assinatura = linhas[ini]
print("  linha %d: %s" % (ini + 1, assinatura.strip()))

# candidatos a variavel da remessa
params = re.findall(r"(\w+)\s*(?::[^,=)]+)?\s*(?:=[^,)]*)?", assinatura)
candidatos = [p for p in params if p in ("remessa", "numero", "numero_remessa", "sel", "chave")]

for k in range(ini, alvo):
    m = re.match(r"^(\s*)remessa\s*=\s*(.+)$", linhas[k])
    if m:
        candidatos.insert(0, "remessa")

var = None
for c in ("remessa", "numero_remessa", "numero"):
    if c in candidatos:
        var = c
        break
if var is None and candidatos:
    var = candidatos[0]

print("  variavel da remessa: %s" % (var or "NAO IDENTIFICADA"))

print()
print("=" * 78)
print("3. TRECHO ATUAL  (linhas %d-%d)" % (max(1, alvo - 22), alvo + 6))
print("=" * 78)
for k in range(max(0, alvo - 22), min(len(linhas), alvo + 6)):
    marca = ">>" if k == alvo else "  "
    print("%s %4d | %s" % (marca, k + 1, linhas[k][:96]))

if var is None:
    print()
    print("Nao consegui identificar a variavel da remessa nesta funcao.")
    print("Me mande o trecho acima e eu ajusto o bloco na mao.")
    raise SystemExit(1)

ind = " " * (len(linhas[alvo]) - len(linhas[alvo].lstrip()))

BLOCO = [
    ind + 'st.markdown("**Documentos originais**")',
    ind + "try:",
    ind + "    from visualizador import mostrar_documentos",
    ind + "",
    ind + "    mostrar_documentos(%s, colunas=1, zoom=1.0)" % var,
    ind + "except Exception as _e:",
    ind + '    st.warning("Visualizador indisponivel: %s" % _e)',
    ind + "",
]

novo = "\n".join(linhas[:alvo] + BLOCO + linhas[alvo:])
if original.endswith("\n"):
    novo += "\n"

print()
print("=" * 78)
print("4. DEPOIS")
print("=" * 78)
novas = novo.splitlines()
for k in range(max(0, alvo - 6), min(len(novas), alvo + len(BLOCO) + 5)):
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
    print("  python patch_main_visualizador.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print()
print("REINICIE o servidor: Ctrl+C e 'streamlit run main.py'")
