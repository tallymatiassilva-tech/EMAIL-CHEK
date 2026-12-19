"""Troca o radio de zoom por botoes + e -, junto com tela cheia.

CORRIGIDO
  O gerador anterior fazia "\\\\n".join(novas), que produz barra invertida
  mais n, e nao quebra de linha. main.py virava uma linha unica e o Python
  recusava com "unexpected character after line continuation".
  Aqui a juncao usa quebra de linha real.

O QUE FAZ
  Localiza em _detalhe o bloco:
      _zoom_docs = st.radio(...)
      _docs_cheia = st.checkbox(...)
  e substitui por uma linha de controles:
      [ - ]  [ 150% ]  [ + ]  [ tela cheia ]

  O valor fica em st.session_state.zoom_docs_valor, de 100% a 400% em
  passos de 50%. _zoom_docs e _docs_cheia continuam existindo, com os
  mesmos nomes, para o desenho logo abaixo nao mudar.

NAO ALTERA
  mostrar_documentos, _form_campos, controle_baixa, reprocessar.

USO
  python botoes_zoom.py            # mostra
  python botoes_zoom.py --aplicar  # grava, com backup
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
MAIN = Path("main.py")
VIZ = Path("visualizador.py")

BLOCO = """    if "zoom_docs_valor" not in st.session_state:
        st.session_state.zoom_docs_valor = 1.0

    _zm, _zv, _zp, _zc = st.columns([1, 1, 1, 2])
    if _zm.button("-", key="zoom_menos", help="Diminuir os documentos"):
        st.session_state.zoom_docs_valor = max(
            1.0, round(st.session_state.zoom_docs_valor - 0.5, 1))
    if _zp.button("+", key="zoom_mais", help="Aumentar os documentos"):
        st.session_state.zoom_docs_valor = min(
            4.0, round(st.session_state.zoom_docs_valor + 0.5, 1))
    _zv.markdown(
        "**%d%%**" % int(round(st.session_state.zoom_docs_valor * 100)))
    _docs_cheia = _zc.checkbox(
        "Tela cheia",
        key="docs_cheia",
        help="Documentos acima dos campos, na largura toda.")
    _zoom_docs = st.session_state.zoom_docs_valor"""

NL = chr(10)

print("=" * 74)
print("1. ESTADO")
print("=" * 74)

if not MAIN.is_file():
    sys.exit("main.py nao encontrado")

if VIZ.is_file():
    v = VIZ.read_text(encoding="utf-8-sig")
    ok_viz = "overflow:auto" in v and "base64" in v
    print("  visualizador.py em v10 : %s" % ("sim" if ok_viz else "NAO"))
    if not ok_viz:
        print()
        print("  Rode primeiro: python zoom_v10.py --aplicar")
        raise SystemExit(1)
else:
    sys.exit("visualizador.py nao encontrado")

txt = MAIN.read_text(encoding="utf-8-sig")
arv = ast.parse(txt)
det = next((n for n in arv.body
            if isinstance(n, ast.FunctionDef) and n.name == "_detalhe"), None)
if det is None:
    sys.exit("_detalhe nao encontrado")

print("  _detalhe: linhas %d-%d" % (det.lineno, det.end_lineno))

if "zoom_docs_valor" in txt:
    print("  botoes ja aplicados. Nada a fazer.")
    raise SystemExit(0)

ini = fim = None
for n in ast.walk(det):
    if isinstance(n, ast.Assign):
        alvo = getattr(n.targets[0], "id", "")
        if alvo == "_zoom_docs":
            ini = n.lineno - 1
            print("  _zoom_docs em linha %d" % n.lineno)
        elif alvo == "_docs_cheia" and ini is not None:
            fim = n.end_lineno
            print("  _docs_cheia em linha %d" % n.lineno)
            break

if ini is None or fim is None:
    print()
    print("  Nao localizei o bloco de zoom. Nada gravado.")
    raise SystemExit(1)

linhas = txt.splitlines()
print()
print("  substituindo linhas %d-%d" % (ini + 1, fim))
for k in range(ini, fim):
    print("    | %s" % linhas[k][:84])

novas = linhas[:ini] + BLOCO.splitlines() + linhas[fim:]
novo = NL.join(novas) + (NL if txt.endswith(NL) else "")

print()
print("=" * 74)
print("2. DEPOIS")
print("=" * 74)
for k in range(ini, ini + len(BLOCO.splitlines())):
    print("%4d |%s" % (k + 1, novas[k][:86]))
print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

print()
print("=" * 74)
print("3. VALIDACAO")
print("=" * 74)
try:
    a2 = ast.parse(novo)
    print("  sintaxe              : ok")
except SyntaxError as e:
    print("  sintaxe              : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

d2 = next(n for n in a2.body
          if isinstance(n, ast.FunctionDef) and n.name == "_detalhe")
seg = ast.get_source_segment(novo, d2) or ""

checagens = [
    ("radio removido", "st.radio" not in seg),
    ("botao mais", 'key="zoom_mais"' in seg),
    ("botao menos", 'key="zoom_menos"' in seg),
    ("tela cheia junto", "_docs_cheia = _zc.checkbox" in seg),
    ("_zoom_docs definido", "_zoom_docs = st.session_state.zoom_docs_valor" in seg),
    ("limite 400%", "4.0, round(" in seg),
    ("piso 100%", "max(" in seg and "1.0, round(" in seg),
    ("mostrar_documentos intacto", "mostrar_documentos" in seg),
    ("_form_campos intacto", "_form_campos" in seg),
    ("controle_baixa intacto", "controle_baixa" in seg),
]
falhou = False
for rot, ok in checagens:
    print("  %-26s: %s" % (rot, "ok" if ok else "FALHOU"))
    if not ok:
        falhou = True
if falhou:
    raise SystemExit("NAO GRAVADO")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python botoes_zoom.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = MAIN.with_suffix(".py.bak_botoes_%s" % stamp)
shutil.copy2(MAIN, bak)
MAIN.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
