"""Diagnostica e aplica o visualizador na aba 2.

SEM --aplicar : so diagnostica.
COM --aplicar : grava, com backup.
"""
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
TELA = Path("tela_revisar.py")
VIS = Path("visualizador.py")

print("=" * 78)
print("DIAGNOSTICO")
print("=" * 78)

# 1. visualizador.py
if not VIS.is_file():
    print("  visualizador.py            : NAO EXISTE")
    sys.exit("  Crie o modulo antes. Sem ele o patch cai no fallback de texto.")
txt_vis = VIS.read_text(encoding="utf-8-sig")
tem_func = "def mostrar_documentos" in txt_vis
print("  visualizador.py            : existe")
print("  mostrar_documentos()       : %s" % ("ok" if tem_func else "AUSENTE"))

# 2. dependencias
for mod in ("streamlit", "fitz", "pymupdf"):
    try:
        __import__(mod)
        print("  import %-18s: ok" % mod)
    except ImportError:
        print("  import %-18s: ausente" % mod)

# 3. tela_revisar.py
if not TELA.is_file():
    sys.exit("  tela_revisar.py NAO EXISTE nesta pasta")
original = TELA.read_text(encoding="utf-8-sig")
linhas = original.splitlines()

if "mostrar_documentos(" in original:
    print("  tela_revisar.py            : JA PATCHADO")
    print()
    print("  O bloco existe no arquivo. Se ainda nao aparece na tela,")
    print("  o Streamlit nao recarregou. Pare o servidor (Ctrl+C) e rode")
    print("  'streamlit run app.py' de novo.")
    sys.exit(0)

print("  tela_revisar.py            : NAO PATCHADO  <- causa do problema")

ini = next((k for k, l in enumerate(linhas)
            if l.strip().startswith("with col_dir:")), None)
if ini is None:
    sys.exit("  'with col_dir:' nao encontrado")
fim = next((k for k in range(ini + 1, min(ini + 8, len(linhas)))
            if "_painel_texto(detalhe)" in linhas[k]), None)
if fim is None:
    sys.exit("  '_painel_texto(detalhe)' nao encontrado")

print()
print("  TRECHO ATUAL (linhas %d-%d):" % (ini + 1, fim + 1))
for k in range(ini, fim + 1):
    print("     %4d | %s" % (k + 1, linhas[k]))

NOVO = '''    with col_dir:
        st.markdown("**Documentos originais**")
        _zoom = st.slider(
            "Zoom", 0.8, 2.5, 1.0, 0.1,
            key="zoom_doc_%s" % remessa,
            help="Aumenta a resolucao da renderizacao. O documento ocupa a "
                 "largura da coluna; use Baixar para abrir em tamanho real.",
        )
        try:
            from visualizador import mostrar_documentos

            mostrar_documentos(remessa, colunas=1, zoom=_zoom)
        except Exception as _e:
            st.error("Visualizador indisponivel: %s" % _e)
            import traceback

            st.code(traceback.format_exc(), language=None)
            _painel_texto(detalhe)
'''.splitlines()

novo = "\n".join(linhas[:ini] + NOVO + linhas[fim + 1:])
if original.endswith("\n"):
    novo += "\n"

print()
print("=" * 78)
print("DEPOIS")
print("=" * 78)
novas = novo.splitlines()
for k in range(ini, min(len(novas), ini + len(NOVO))):
    print("     %4d | %s" % (k + 1, novas[k]))

if not APLICAR:
    print()
    print("Nada gravado. Para aplicar:")
    print("  python aplicar_visualizador.py --aplicar")
    sys.exit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = TELA.with_suffix(".py.bak_%s" % stamp)
shutil.copy2(TELA, bak)
TELA.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print()
print("Agora REINICIE o servidor:")
print("  Ctrl+C  e depois  streamlit run app.py")
