"""Documento original na coluna direita de _tela_detalhe (aba 2). v2

ANTES
    with col_dir:
        _painel_texto(detalhe)

DEPOIS
    with col_dir:
        duas abas: "Documento original" (padrao) e "Texto extraido".
        O PDF fica ao lado dos campos de correcao, sem rolar a tela.

NAO MUDA
  col_esq, _painel_campos, _painel_divergencias, _rodape, o botao
  Voltar, nem os metricos. So o conteudo da coluna direita.

GUARDA
  try/except dentro da aba. Se visualizador.py faltar ou o PyMuPDF
  falhar, aparece um aviso e o texto extraido continua acessivel
  na outra aba.

USO
  python patch_aba2_documentos.py            (mostra o diff)
  python patch_aba2_documentos.py --aplicar  (grava, com backup)
"""
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("tela_revisar.py")

NOVO = '''    with col_dir:
        _aba_doc, _aba_txt = st.tabs(["Documento original", "Texto extraido"])
        with _aba_doc:
            try:
                from visualizador import mostrar_documentos

                _zoom = st.slider(
                    "Zoom do documento", 0.8, 2.5, 1.0, 0.1,
                    key="zoom_doc_%s" % remessa,
                    help="Aumenta a resolucao da renderizacao. O documento "
                         "ocupa a largura da coluna; use Baixar para ver "
                         "em tamanho real.",
                )
                mostrar_documentos(remessa, colunas=1, zoom=_zoom)
            except Exception as _e:
                st.warning("Visualizador indisponivel: %s" % _e)
                _painel_texto(detalhe)
        with _aba_txt:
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

print()
print("  caracteres: %d -> %d" % (len(original), len(novo)))

if not APLICAR:
    print()
    print("Nada foi gravado. Para aplicar:")
    print("  python patch_aba2_documentos.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("Gravado. Backup: %s" % bak.name)
print("Abra o app, entre na aba de pendencias e abra uma remessa.")
