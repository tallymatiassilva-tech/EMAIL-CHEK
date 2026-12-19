"""Distingue layout nao reconhecido, PDF escaneado e documento de outro tipo.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

POR QUE ESTE PASSO EXISTE
    A auditoria anterior mostrou 668 remessas com PDF na pasta que o
    banco nao vinculou, mas o cruzamento com classificador_conteudo
    devolveu DOCUMENTO_DESCONHECIDO em 1371 de 1371 PDFs. Cem por cento
    indica erro na forma da chamada, nao resultado de classificacao.
    Enquanto isso nao for conferido, nao da para dizer se a falha e de
    layout, de PDF sem camada de texto ou de arquivo de outro tipo.

COMO DECIDE
    Para uma amostra dos PDFs nao vinculados, extrai o texto direto com
    PyMuPDF e mostra:
      - tamanho do texto     -> 0 chars significa escaneado
      - inicio do conteudo   -> diz que documento e
      - resultado do classificador chamado do jeito correto
    e imprime a assinatura real da funcao, para nao repetir o erro.
"""
import importlib
import inspect
import os
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

try:
    import pymupdf
except Exception:
    try:
        import fitz as pymupdf
    except Exception:
        try:
            import fitz as pymupdf
        except Exception:
            pymupdf = None

IGNORAR = {".venv", "venv", "__pycache__", ".git", ".idea", ".vscode",
           "node_modules", "exportacoes"}
AMOSTRA = 20


def texto_pdf(caminho):
    if pymupdf is None:
        return None
    try:
        with pymupdf.open(caminho) as doc:
            return "\n".join(p.get_text() for p in doc)
    except Exception:
        return None


# ------------------------------------------------------- assinatura real
classificar = None
origem_cls = ""
for nome_mod in ("classificador_conteudo", "classifier", "classificador"):
    try:
        mod = importlib.import_module(nome_mod)
    except Exception:
        continue
    for fn in ("classificar", "classificar_pdf", "classificar_arquivo",
               "detectar_tipo", "identificar"):
        if hasattr(mod, fn):
            classificar = getattr(mod, fn)
            origem_cls = "%s.%s" % (nome_mod, fn)
            break
    if classificar:
        break

print("=" * 78)
print("1. O CLASSIFICADOR")
print("=" * 78)
if classificar is None:
    print("  nao encontrado")
else:
    print("  funcao   : %s" % origem_cls)
    try:
        print("  assinatura: %s" % inspect.signature(classificar))
    except Exception:
        print("  assinatura ilegivel")
    try:
        fonte = inspect.getsource(classificar)
        doc = inspect.getdoc(classificar) or ""
        print()
        print("  docstring: %s" % (doc.strip().split("\n")[0][:120] or "(vazia)"))
        print()
        print("  primeiras linhas da implementacao:")
        for linha in fonte.split("\n")[:14]:
            print("    %s" % linha[:110])
    except Exception as e:
        print("  fonte indisponivel: %s" % e)

# ------------------------------------------------------- coleta dos orfaos
with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, status, caminho_guia, "
        "caminho_comp_jadlog, caminho_comp_cliente FROM reembolsos "
        "ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]


def p(r, col):
    return (r.get(col) or "").strip()


todos = [p(r, c) for r in regs for c in
         ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente")
         if p(r, c)]
vinculados = {Path(x).name.lower() for x in todos}

sem = [r for r in regs if not p(r, "caminho_comp_cliente")]
pastas = {}
if todos:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(x) for x in todos]))
        if raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        raiz = Path(".")
else:
    raiz = Path(".")

if raiz.is_dir():
    for d in raiz.rglob("*"):
        if d.is_dir() and d.name.isdigit() and not any(
                parte in IGNORAR for parte in d.parts):
            pastas.setdefault(d.name, d)

orfaos = []
for r in sem:
    pasta = None
    for col in ("caminho_comp_jadlog", "caminho_guia"):
        if p(r, col):
            cand = Path(p(r, col)).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        pasta = pastas.get(r["numero_remessa"])
    if pasta is None or not pasta.is_dir():
        continue
    for x in pasta.glob("*.pdf"):
        if x.name.lower() not in vinculados:
            orfaos.append((r, x))

print()
print("=" * 78)
print("2. AMOSTRA DE %d PDFs NAO VINCULADOS" % min(AMOSTRA, len(orfaos)))
print("=" * 78)

com_texto = sem_texto = erro = 0
dist_cls = Counter()

for r, x in orfaos[:AMOSTRA]:
    t = texto_pdf(x)
    print("-" * 78)
    print("  %s / %s" % (r["numero_remessa"], x.name[:52]))
    if t is None:
        erro += 1
        print("    leitura      : FALHOU")
        continue
    t = re.sub(r"\s+", " ", t).strip()
    print("    texto        : %d caracteres" % len(t))
    if len(t) < 40:
        sem_texto += 1
        print("    natureza     : PDF SEM CAMADA DE TEXTO (escaneado)")
    else:
        com_texto += 1
        print("    inicio       : %s" % t[:220])

    if classificar:
        # tenta pelo texto e pelo caminho, na ordem que a assinatura indicar
        try:
            params = list(inspect.signature(classificar).parameters)
        except Exception:
            params = []
        alvo = t if params and re.search(
            r"text|texto|conteudo", params[0], re.I) else str(x)
        try:
            res = classificar(alvo)
        except Exception as e:
            res = "ERRO: %s" % type(e).__name__
        chave = str(res)[:56]
        dist_cls[chave] += 1
        print("    classificador: %s" % chave)

print()
print("=" * 78)
print("3. LEITURA DA AMOSTRA")
print("=" * 78)
print("  com texto legivel : %d" % com_texto)
print("  sem texto (scan)  : %d" % sem_texto)
print("  falha de leitura  : %d" % erro)
if dist_cls:
    print()
    print("  o que o classificador devolveu:")
    for k, v in dist_cls.most_common(8):
        print("    %-58s %3d" % (k, v))

print()
print("=" * 78)
print("4. O QUE ISSO RESPONDE")
print("=" * 78)
if sem_texto > com_texto:
    print("  A maioria dos nao vinculados nao tem camada de texto. A falha")
    print("  nao e de layout: nao ha texto para reconhecer. Caminho: OCR.")
elif com_texto > 0 and dist_cls and all(
        "DESCONHECIDO" in k for k in dist_cls):
    print("  Ha texto nos PDFs, mas o classificador devolve desconhecido em")
    print("  todos. Isso aponta erro na chamada ou lacuna real de layout.")
    print("  A secao 1 mostra a assinatura: confira se o argumento e texto.")
elif com_texto > 0:
    print("  Ha texto e o classificador ja distingue alguns. Se aparecer")
    print("  algo como comprovante nas linhas acima, o problema esta na")
    print("  gravacao do vinculo, nao na leitura.")
else:
    print("  amostra inconclusiva.")

print()
print("fim. nada foi alterado.")
