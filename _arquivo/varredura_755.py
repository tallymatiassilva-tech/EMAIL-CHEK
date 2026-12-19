"""Varredura completa: as 755, com dedupe e texto dos desconhecidos.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

O QUE A AMOSTRA DE 120 JA MOSTROU
    zero casos de comprovante do cliente nao vinculado
    215 arquivos eram copias _N ou md5 repetido
    3 PDFs SICREDI com 915 chars de texto classificados como
      DESCONHECIDO (score 0). Aqui esta o achado a investigar: o
      arquivo tem texto, o classificador nao reconhece nenhum sinal.

O QUE ESTE SCRIPT FAZ
    Repete a analise nas 755 e, para todo PDF nao vinculado que voltar
    DESCONHECIDO mas tiver texto, imprime o comeco do conteudo e agrupa
    por assinatura provavel. E o que diz se falta regra de layout ou se
    o arquivo nao e comprovante nenhum.

USO
    python varredura_755.py
"""
import hashlib
import importlib
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

IGNORAR = {".venv", "venv", "__pycache__", ".git", ".idea", ".vscode",
           "node_modules", "exportacoes"}
TETO_PDFS = 8

try:
    import pymupdf
except Exception:
    try:
        import fitz as pymupdf
    except Exception:
        pymupdf = None


def texto_pdf(caminho):
    if pymupdf is None:
        return ""
    try:
        with pymupdf.open(caminho) as d:
            return re.sub(r"\s+", " ",
                          "\n".join(p.get_text() for p in d)).strip()
    except Exception:
        return ""


def md5(caminho, limite=1 << 20):
    h = hashlib.md5()
    try:
        with open(caminho, "rb") as f:
            h.update(f.read(limite))
        return h.hexdigest()
    except Exception:
        return ""


def normalizar(nome):
    return re.sub(r"_\d+$", "", Path(nome).stem.lower())


mod = importlib.import_module("document_classifier")
classificar = mod.classificar

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, status, caminho_guia, "
        "caminho_comp_jadlog, caminho_comp_cliente FROM reembolsos "
        "ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]


def p(r, col):
    return (r.get(col) or "").strip()


caminhos = [(p(r, c), r["numero_remessa"]) for r in regs
            for c in ("caminho_guia", "caminho_comp_jadlog",
                      "caminho_comp_cliente") if p(r, c)]
nomes = {Path(x).name.lower() for x, _ in caminhos}
nomes_norm = {normalizar(Path(x).name) for x, _ in caminhos}
md5s = {md5(x) for x, _ in caminhos if Path(x).is_file()}
md5s.discard("")

sem = [r for r in regs if not p(r, "caminho_comp_cliente")]

raiz = Path(".")
if caminhos:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(x) for x, _ in caminhos]))
        if raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        pass

pastas_idx = {d.name: d for d in raiz.rglob("*")
              if d.is_dir() and not any(x in IGNORAR for x in d.parts)}

print("=" * 78)
print("VARREDURA DAS %d SEM COMPROVANTE DO CLIENTE" % len(sem))
print("=" * 78)

cont = Counter()
copias = 0
desconhecidos = defaultdict(list)

for i, r in enumerate(sem, 1):
    if i % 50 == 0:
        print("  ... %d/%d" % (i, len(sem)))

    pasta = None
    for col in ("caminho_comp_jadlog", "caminho_guia"):
        if p(r, col):
            cand = Path(p(r, col)).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        pasta = pastas_idx.get(r["numero_remessa"])
    if pasta is None or not pasta.is_dir():
        cont["PASTA_NAO_LOCALIZADA"] += 1
        continue

    pdfs = [x for x in pasta.glob("*.pdf")]
    if not pdfs:
        cont["SEM_PDF_NA_PASTA"] += 1
        continue

    novos = []
    for x in pdfs:
        if x.name.lower() in nomes:
            continue
        if normalizar(x.name) in nomes_norm:
            copias += 1
            continue
        d = md5(x)
        if d and d in md5s:
            copias += 1
            continue
        novos.append(x)

    if not novos:
        cont["SO_ARQUIVO_JA_VINCULADO"] += 1
        continue

    achou, tem_txt, desconhecido_txt = False, False, []
    for x in novos[:TETO_PDFS]:
        try:
            tipo, _ = classificar(x)
        except Exception:
            continue
        tipo = str(tipo)
        if tipo == "COMPROVANTE_REEMBOLSO":
            achou = True
            break
        if tipo != "DESCONHECIDO":
            tem_txt = True
        else:
            t = texto_pdf(x)
            if len(t) >= 80:
                desconhecido_txt.append((x, t))

    if achou:
        cont["TEM_COMPROVANTE_NAO_VINCULADO"] += 1
    elif tem_txt:
        cont["SO_GUIA_E_JADLOG"] += 1
    elif desconhecido_txt:
        cont["DESCONHECIDO_COM_TEXTO"] += 1
        for x, t in desconhecido_txt[:1]:
            chave = Path(x.name).stem.split("_")[0][:24].lower()
            desconhecidos[chave].append((r["numero_remessa"], x.name, t))
    else:
        cont["SEM_TEXTO_LEGIVEL"] += 1

print()
print("=" * 78)
print("RESULTADO DAS %d" % len(sem))
print("=" * 78)
for k, v in cont.most_common():
    print("  %-34s %4d" % (k, v))
print()
print("  copias ignoradas                           %4d" % copias)

if desconhecidos:
    print()
    print("=" * 78)
    print("DESCONHECIDOS COM TEXTO LEGIVEL - %d grupo(s)"
          % len(desconhecidos))
    print("=" * 78)
    for chave, itens in sorted(desconhecidos.items(),
                               key=lambda kv: -len(kv[1])):
        print()
        print("  GRUPO %s  (%d remessa(s))" % (chave, len(itens)))
        rem, nome, t = itens[0]
        print("    ex: %s / %s" % (rem, nome))
        print("    texto: %s" % t[:400])
        if len(itens) > 1:
            print("    outras: %s"
                  % ", ".join(x[0] for x in itens[1:8]))

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
n_ok = cont.get("TEM_COMPROVANTE_NAO_VINCULADO", 0)
n_desc = cont.get("DESCONHECIDO_COM_TEXTO", 0)
print("  comprovante do cliente nao vinculado : %d" % n_ok)
print("  arquivo com texto nao reconhecido    : %d" % n_desc)
if n_ok:
    print()
    print("  Ha casos reais de layout nao identificado.")
if n_desc:
    print()
    print("  Ha arquivos com texto que o classificador nao reconhece.")
    print("  Os grupos acima dizem se falta regra ou se nao e comprovante.")

print()
print("fim. nada foi alterado.")
