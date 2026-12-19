"""Troca o painel de texto pelos documentos originais (aba 2).

ANTES (dentro de _tela_detalhe)
    with col_dir:
        _painel_texto(detalhe)

DEPOIS
    with col_dir:
        zoom + documentos renderizados.

  _painel_texto nao e apagada: continua definida, caso outro ponto a use.
  Se o visualizador falhar, ela e chamada como reserva.

NAO MUDA
  col_esq, _painel_campos, _painel_divergencias, _rodape, botao Voltar,
  metricos, pipeline, banco, export. Nenhuma logica alterada.

USO
  python patch_aba2.py            (mostra o diff)
  python patch_aba2.py --aplicar  (grava, com backup)
"""
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("tela_revisar.py")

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
            st.warning("Visualizador indisponivel: %s" % _e)
            _painel_texto(detalhe)
'''.splitlines()

if not ALVO.is_file():
    raise SystemExit("tela_revisar.py nao encontrado nesta pasta")

original = ALVO.read_text(encoding="utf-8-sig")
linhas = original.splitlines()

if "mostrar_documentos(" in original:
    print("JA APLICADO: tela_revisar.py ja chama mostrar_documentos.")
    raise SystemExit(0)

ini = next((k for k, l in enumerate(linhas)
            if l.strip().startswith("with col_dir:")), None)
if ini is None:
    raise SystemExit("'with col_dir:' nao encontrado")

fim = next((k for k in range(ini + 1, min(ini + 8, len(linhas)))
            if "_painel_texto(detalhe)" in linhas[k]), None)
if fim is None:
    raise SystemExit("'_painel_texto(detalhe)' nao encontrado depois de col_dir")

print("=" * 78)
print("TRECHO ATUAL  (linhas %d-%d)" % (ini + 1, fim + 1))
print("=" * 78)
for k in range(max(0, ini - 6), min(len(linhas), fim + 4)):
    marca = ">>" if ini <= k <= fim else "  "
    print("%s %4d | %s" % (marca, k + 1, linhas[k][:100]))

novo = "\n".join(linhas[:ini] + NOVO + linhas[fim + 1:])
if original.endswith("\n"):
    novo += "\n"

print()
print("=" * 78)
print("DEPOIS")
print("=" * 78)
novas = novo.splitlines()
for k in range(max(0, ini - 6), min(len(novas), ini + len(NOVO) + 4)):
    print("   %4d | %s" % (k + 1, novas[k][:100]))

vis = Path("visualizador.py")
print()
if not vis.is_file():
    print("!! visualizador.py NAO EXISTE nesta pasta.")
    print("   Crie com o script anterior antes de aplicar.")
elif "def mostrar_documentos" not in vis.read_text(encoding="utf-8-sig"):
    print("!! visualizador.py existe mas nao tem mostrar_documentos().")
else:
    print("  visualizador.py: ok")

if not APLICAR:
    print()
    print("Nada foi gravado. Para aplicar:")
    print("  python patch_aba2.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("Gravado. Backup: %s" % bak.name)
