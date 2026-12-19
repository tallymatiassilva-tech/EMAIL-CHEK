"""Adiciona controle de zoom e tela cheia para os documentos em _detalhe.

ANTES
  mostrar_documentos(remessa, colunas=2, zoom=1.0)  -> tamanho fixo

DEPOIS
  st.radio de zoom (100/150/200/300%) + checkbox "Documentos em tela cheia"
    marcado   -> documentos acima dos campos, largura total, colunas=1
    desmarcado-> layout lado a lado, com o zoom escolhido

O QUE FAZ
  Localiza, dentro de _detalhe(), o expander que chama mostrar_documentos
  e a chamada de _form_campos. Reconstroi o trecho entre os dois.
  As linhas do expander (try/except) sao preservadas: so mudam de recuo,
  e zoom/colunas passam a vir dos controles.

NAO ALTERA
  metricas, motivo, controle_baixa, reprocessar, classificacao manual.

RECUSA GRAVAR SE
  - nao achar o expander ou a chamada de _form_campos
  - a chamada de mostrar_documentos estiver quebrada em varias linhas
  - a sintaxe nao compilar
  - a contagem de chamadas no AST nao bater com o esperado

USO
  python zoom_documentos.py            # mostra
  python zoom_documentos.py --aplicar  # grava, com backup
"""
import ast
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arvore = ast.parse(orig)


def linha(c="="):
    print(c * 74)


def recuo(s):
    return len(s) - len(s.lstrip())


detalhe = None
for n in arvore.body:
    if isinstance(n, ast.FunctionDef) and n.name == "_detalhe":
        detalhe = n
        break

if detalhe is None:
    sys.exit("_detalhe nao encontrado")

print()
linha()
print("1. ESTADO ATUAL")
linha()
print("  _detalhe: linhas " + str(detalhe.lineno) + "-" + str(detalhe.end_lineno))

if "_zoom_docs" in orig:
    print()
    print("  ja aplicado (_zoom_docs presente). Nada a fazer.")
    raise SystemExit(0)

ind = " " * detalhe.body[0].col_offset

# ---------------------------------------------------------------- localizar
with_exp = None
with_docs = None
assign_cols = None

for n in ast.walk(detalhe):
    if isinstance(n, ast.With):
        seg = ast.get_source_segment(orig, n) or ""
        cabeca = (seg.splitlines() or [""])[0]
        if "st.expander" in cabeca and "mostrar_documentos" in seg and with_exp is None:
            with_exp = n
        if "_col_docs" in cabeca and with_docs is None:
            with_docs = n
    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
        if getattr(n.value.func, "attr", "") == "columns":
            if len(n.targets) == 1 and isinstance(n.targets[0], ast.Tuple):
                nomes = [getattr(e, "id", "") for e in n.targets[0].elts]
                if "_col_campos" in nomes and "_col_docs" in nomes:
                    assign_cols = n

chamadas = [n for n in ast.walk(detalhe)
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_form_campos"]

print("  expander de documentos : " + ("linha " + str(with_exp.lineno) if with_exp else "NAO ACHADO"))
print("  chamada _form_campos   : " + ("linha " + str(chamadas[0].lineno) if chamadas else "NAO ACHADA"))
print("  layout lado a lado     : " + ("presente" if (assign_cols and with_docs) else "ausente"))

if with_exp is None or not chamadas:
    sys.exit("NAO GRAVADO: nao localizei o expander e _form_campos")

chamada = chamadas[0]
form_call = linhas[chamada.lineno - 1].strip()
if not form_call.endswith(")"):
    print("  _form_campos quebrada em varias linhas: " + form_call[:70])
    raise SystemExit("NAO GRAVADO: chame em uma linha para eu poder mover")

doc_line = None
for k in range(with_exp.body[0].lineno - 1, with_exp.end_lineno):
    if "mostrar_documentos(" in linhas[k]:
        doc_line = linhas[k]
        break
if doc_line is None:
    sys.exit("NAO GRAVADO: linha de mostrar_documentos nao encontrada")

print("  chamada do visualizador: " + doc_line.strip()[:80])

# ---------------------------------------------------------------- recorte
if assign_cols is not None and with_docs is not None:
    inicio = min(assign_cols.lineno, with_docs.lineno) - 1
    fim = with_docs.end_lineno
else:
    inicio = with_exp.lineno - 1
    fim = chamada.end_lineno

if inicio > 0 and linhas[inicio - 1].strip() == "st.divider()":
    inicio -= 1
if fim < len(linhas) and linhas[fim - 1].strip() != "" and chamada.end_lineno == fim:
    pass

# corpo interno do expander, sem o "with"
base_recuo = recuo(linhas[with_exp.body[0].lineno - 1])
corpo = []
for k in range(with_exp.body[0].lineno - 1, with_exp.end_lineno):
    l = linhas[k]
    if not l.strip():
        corpo.append("")
        continue
    cru = l[base_recuo:] if l[:base_recuo].strip() == "" else l.lstrip()
    corpo.append(cru)


def ajustar(l):
    if "mostrar_documentos(" in l:
        l = re.sub(r"colunas=\d+", "colunas=@C@", l)
        l = re.sub(r"zoom=[0-9.]+", "zoom=_zoom_docs", l)
        l = re.sub(r"zoom=_zoom\b", "zoom=_zoom_docs", l)
    return l


corpo = [ajustar(l) for l in corpo]


def montar(rec, colunas):
    saida = []
    for l in corpo:
        if not l:
            saida.append("")
        else:
            saida.append(ind + rec + l.replace("@C@", str(colunas)))
    return saida


# ---------------------------------------------------------------- novo bloco
NOVO = [
    ind + "st.divider()",
    ind + "_zoom_docs = st.radio(",
    ind + '    "Tamanho dos documentos",',
    ind + "    options=[1.0, 1.5, 2.0, 3.0],",
    ind + "    horizontal=True,",
    ind + '    format_func=lambda _z: "%d%%" % int(round(_z * 100)),',
    ind + '    key="zoom_docs",',
    ind + ")",
    ind + "_docs_cheia = st.checkbox(",
    ind + '    "Documentos em tela cheia",',
    ind + '    key="docs_cheia",',
    ind + '    help="Mostra os documentos acima dos campos, na largura toda.",',
    ind + ")",
    "",
    ind + "if _docs_cheia:",
    ind + "    with st.expander(\"Documentos originais da remessa\", expanded=True):",
] + montar("        ", 1) + [
    ind + "    st.divider()",
    ind + "    " + form_call,
    ind + "else:",
    ind + "    _col_campos, _col_docs = st.columns([1, 1.4], gap=\"large\")",
    ind + "    with _col_campos:",
    ind + "        " + form_call,
    ind + "    with _col_docs:",
    ind + "        with st.expander(\"Documentos originais da remessa\", expanded=True):",
] + montar("            ", 2)

novas = linhas[:inicio] + NOVO + linhas[fim:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
linha()
print("2. TRECHO ATUAL (substituido)")
linha()
for k in range(inicio, fim):
    print(str(k + 1).rjust(4) + " |" + linhas[k][:86])

print()
linha()
print("3. TRECHO NOVO")
linha()
for k in range(inicio, inicio + len(NOVO)):
    print(str(k + 1).rjust(4) + " |" + novas[k][:86])
print()
print("  linhas: " + str(len(linhas)) + " -> " + str(len(novas)))

# ---------------------------------------------------------------- validacao
print()
linha()
print("4. VALIDACAO")
linha()
try:
    a2 = ast.parse(novo)
    print("  sintaxe                : ok")
except SyntaxError as e:
    print("  sintaxe                : ERRO linha " + str(e.lineno) + ": " + str(e.msg))
    raise SystemExit("NAO GRAVADO")

d2 = None
for n in a2.body:
    if isinstance(n, ast.FunctionDef) and n.name == "_detalhe":
        d2 = n
        break
if d2 is None:
    raise SystemExit("NAO GRAVADO: _detalhe desapareceu")

seg = ast.get_source_segment(novo, d2) or ""
checagens = [
    ("_zoom_docs definido", seg.count("_zoom_docs = st.radio") == 1),
    ("_docs_cheia definido", seg.count("_docs_cheia = st.checkbox") == 1),
    ("mostrar_documentos x2", seg.count("mostrar_documentos(") == 2),
    ("_form_campos x2", seg.count("_form_campos(") == 2),
    ("colunas=1 presente", "colunas=1" in seg),
    ("colunas=2 presente", "colunas=2" in seg),
    ("zoom=_zoom_docs x2", seg.count("zoom=_zoom_docs") == 2),
    ("sem zoom=1.0", "zoom=1.0" not in seg),
    ("controle_baixa intacto", "controle_baixa" in seg),
]
falhou = False
for rot, ok in checagens:
    print("  %-24s: %s" % (rot, "ok" if ok else "FALHOU"))
    if not ok:
        falhou = True
if falhou:
    raise SystemExit("NAO GRAVADO: validacao falhou")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python zoom_documentos.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_zoom_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: " + bak.name)
