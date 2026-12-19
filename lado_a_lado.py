"""Coloca os campos ao lado dos documentos na tela de Pendencias.

ANTES
  expander com os documentos em cima, _form_campos embaixo, largura total.

DEPOIS
  duas colunas lado a lado:
    esquerda -> _form_campos (os campos para corrigir)
    direita  -> expander com os documentos originais

O QUE FAZ
  1. Localiza, dentro de _detalhe(), o With do st.expander dos documentos
     e a chamada de _form_campos.
  2. Reconstroi os dois em duas colunas. As linhas do expander sao
     preservadas: so ganham 4 espacos de recuo e colunas=3 vira colunas=2,
     porque 3 documentos lado a lado em meia tela fica ilegivel.
  3. Valida com AST que _form_campos ficou dentro da coluna esquerda e
     mostrar_documentos dentro da direita.

NAO ALTERA
  metricas, aviso de motivo, controle_baixa, reprocessar, classificacao
  manual, nem qualquer outro trecho de _detalhe.

SE NAO ENCONTRAR O PADRAO
  nao grava e imprime o corpo de _detalhe para analise.

USO
  python lado_a_lado.py            # mostra
  python lado_a_lado.py --aplicar  # grava, com backup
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
ALVO = Path("main.py")

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arvore = ast.parse(orig)


def linha(c="="):
    print(c * 74)


detalhe = None
for n in arvore.body:
    if isinstance(n, ast.FunctionDef) and n.name == "_detalhe":
        detalhe = n
        break

if detalhe is None:
    sys.exit("_detalhe nao encontrado em main.py")

print()
linha()
print("1. ESTADO ATUAL")
linha()
print("  _detalhe: linhas " + str(detalhe.lineno) + "-" + str(detalhe.end_lineno))

if "_col_campos" in orig:
    print()
    print("  ja aplicado (_col_campos presente). Nada a fazer.")
    raise SystemExit(0)

# ---------------------------------------------------------------- localizar
bloco_doc = None
for n in detalhe.body:
    if isinstance(n, ast.With):
        seg = ast.get_source_segment(orig, n) or ""
        if "mostrar_documentos" in seg or "Documentos originais" in seg:
            bloco_doc = n
            break

bloco_form = None
for n in detalhe.body:
    if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call):
        if getattr(n.value.func, "id", "") == "_form_campos":
            bloco_form = n
            break

if bloco_doc is None or bloco_form is None:
    print()
    print("  bloco de documentos : " + ("achado" if bloco_doc else "NAO ACHADO"))
    print("  chamada _form_campos: " + ("achada" if bloco_form else "NAO ACHADA"))
    print()
    print("  Corpo atual de _detalhe:")
    for l in (ast.get_source_segment(orig, detalhe) or "").splitlines():
        print("  | " + l[:90])
    raise SystemExit("NAO GRAVADO: padrao diferente do esperado")

i_doc = bloco_doc.lineno - 1
i_form = bloco_form.lineno - 1

print("  expander documentos : linhas " + str(bloco_doc.lineno) + "-" + str(bloco_doc.end_lineno))
print("  _form_campos        : linha " + str(bloco_form.lineno))

# ---------------------------------------------------------------- sanidade
if i_form < bloco_doc.end_lineno:
    sys.exit("NAO GRAVADO: _form_campos vem antes dos documentos")

for l in linhas[bloco_doc.end_lineno:i_form]:
    s = l.strip()
    if s and s != "st.divider()":
        print("  trecho inesperado entre os blocos: " + repr(s))
        raise SystemExit("NAO GRAVADO: ha codigo entre os dois blocos")

tem_divisor = i_doc > 0 and linhas[i_doc - 1].strip() == "st.divider()"
inicio = i_doc - 1 if tem_divisor else i_doc
fim = bloco_form.end_lineno
print("  substituindo linhas " + str(inicio + 1) + "-" + str(fim))

ind = " " * detalhe.body[0].col_offset
chamada_form = linhas[i_form].strip()

# ---------------------------------------------------------------- montagem
novo_bloco = [
    ind + "st.divider()",
    ind + '_col_campos, _col_docs = st.columns([1, 1], gap="large")',
    ind + "with _col_campos:",
    ind + "    " + chamada_form,
    ind + "with _col_docs:",
]

for k in range(i_doc, bloco_doc.end_lineno):
    l = linhas[k].replace("colunas=3", "colunas=2")
    novo_bloco.append(("    " + l) if l.strip() else "")

novas = linhas[:inicio] + novo_bloco + linhas[fim:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
linha()
print("2. DEPOIS")
linha()
for k in range(inicio, inicio + len(novo_bloco)):
    print(str(k + 1).rjust(4) + " |" + novas[k][:88])

print()
print("  linhas: " + str(len(linhas)) + " -> " + str(len(novas)))

# ---------------------------------------------------------------- validacao
print()
linha()
print("3. VALIDACAO")
linha()
try:
    a2 = ast.parse(novo)
    print("  sintaxe              : ok")
except SyntaxError as e:
    print("  sintaxe              : ERRO linha " + str(e.lineno) + ": " + str(e.msg))
    raise SystemExit("NAO GRAVADO")

d2 = None
for n in a2.body:
    if isinstance(n, ast.FunctionDef) and n.name == "_detalhe":
        d2 = n
        break
if d2 is None:
    raise SystemExit("NAO GRAVADO: _detalhe desapareceu")

# colunas declaradas com dois nomes?
cols = None
for n in ast.walk(d2):
    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
        if getattr(n.value.func, "attr", "") == "columns":
            if len(n.targets) == 1 and isinstance(n.targets[0], ast.Tuple):
                if len(n.targets[0].elts) == 2:
                    cols = n
                    break
if cols is None:
    raise SystemExit("NAO GRAVADO: st.columns com dois nomes nao encontrado")
print("  st.columns           : ok (linha " + str(cols.lineno) + ")")

# _form_campos dentro de um with de _col_campos?
ok_form = False
for n in ast.walk(d2):
    if isinstance(n, ast.With):
        seg = ast.get_source_segment(novo, n) or ""
        cabeca = seg.splitlines()[0] if seg else ""
        if "_form_campos" in seg and "_col_campos" in cabeca:
            ok_form = True
            break
print("  _form_campos na esq. : " + ("ok" if ok_form else "FALHOU"))
if not ok_form:
    raise SystemExit("NAO GRAVADO: _form_campos fora da coluna esquerda")

# documentos dentro de um with de _col_docs?
ok_doc = False
for n in ast.walk(d2):
    if isinstance(n, ast.With):
        seg = ast.get_source_segment(novo, n) or ""
        cabeca = seg.splitlines()[0] if seg else ""
        if "mostrar_documentos" in seg and "_col_docs" in cabeca:
            ok_doc = True
            break
print("  documentos na dir.   : " + ("ok" if ok_doc else "FALHOU"))
if not ok_doc:
    raise SystemExit("NAO GRAVADO: documentos fora da coluna direita")

seg_d2 = ast.get_source_segment(novo, d2) or ""
print("  colunas=2 nos docs   : " + ("ok" if "colunas=2" in seg_d2 else "FALTA"))
print("  colunas=3 removido   : " + ("ok" if "colunas=3" not in seg_d2 else "FALTA"))
print("  uma chamada ao form  : " + ("ok" if seg_d2.count("_form_campos") == 1 else "FALTA"))
print("  controle_baixa inteiro: " + ("ok" if "controle_baixa" in seg_d2 else "FALTA"))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python lado_a_lado.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_lado_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: " + bak.name)
