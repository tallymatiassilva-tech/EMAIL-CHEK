"""Qual PDF tem texto e o classificador NAO reconhece. Residuo real.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

CORRIGE O ERRO DA VARREDURA ANTERIOR
    O contador `arquivo com texto nao reconhecido` so somava quando TODOS
    os arquivos da pasta davam desconhecido. Como as pastas tambem tinham
    guia e comprovante Jadlog reconhecidos, os Sicredi e o Banrisul
    ficaram dentro de SO_GUIA_E_JADLOG e o relatorio mostrou 0. Este
    script conta por ARQUIVO, nao por pasta, e nao esconde nada.

O QUE ISSO RESPONDE
    Das 755 sem comprovante do cliente:
      - existe PDF com texto que o classificador nao identifica?
      - quais sao, de que banco, e o texto e de comprovante?
    Se for comprovante de transferencia, falta regra de layout.
    Se for fatura, boleto ou termo, o banco esta certo em nao vincular.

USO
    python residuo_layout.py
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

try:
    import pymupdf
except Exception:
    import fitz as pymupdf

IGNORAR = {".venv", "venv", "__pycache__", ".git", ".idea", ".vscode",
           "node_modules", "exportacoes"}
MIN_CHARS = 80

BANCOS = ("sicredi", "banrisul", "itau", "itaú", "bradesco", "caixa",
          "santander", "nubank", "nubank", "inter", "c6 bank", "sicoob",
          "mercado pago", "picpay", "cresol", "unicred", "viacredi")


def texto_pdf(caminho):
    try:
        with pymupdf.open(caminho) as d:
            return re.sub(r"\s+", " ",
                          "\n".join(p.get_text() for p in d)).strip()
    except Exception:
        return ""


def md5(caminho):
    h = hashlib.md5()
    try:
        with open(caminho, "rb") as f:
            h.update(f.read(1 << 20))
        return h.hexdigest()
    except Exception:
        return ""


def normalizar(nome):
    return re.sub(r"_\d+$", "", Path(nome).stem.lower())


def grupo_de(nome, texto):
    alvo = (nome + " " + texto[:400]).lower()
    for banco in BANCOS:
        if banco in alvo:
            return banco.upper()
    return "OUTROS"


mod = importlib.import_module("document_classifier")
classificar = mod.classificar

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, status, caminho_guia, caminho_comp_jadlog, "
        "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa"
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

pastas = {d.name: d for d in raiz.rglob("*")
          if d.is_dir() and not any(x in IGNORAR for x in d.parts)}

print("=" * 78)
print("RESIDUO: PDF com texto que o classificador nao identifica")
print("=" * 78)

residuo = defaultdict(list)
nao_vinculado_cliente = []
cont = Counter()
vistos = set()

for i, r in enumerate(sem, 1):
    if i % 100 == 0:
        print("  ... %d/%d" % (i, len(sem)))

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
        chave = (str(x).lower())
        if chave in vistos:
            continue
        vistos.add(chave)
        if x.name.lower() in nomes:
            continue
        if normalizar(x.name) in nomes_norm:
            continue
        d = md5(x)
        if d and d in md5s:
            continue

        try:
            tipo, conf = classificar(x)
        except Exception:
            continue
        tipo = str(tipo)

        if tipo == "COMPROVANTE_REEMBOLSO":
            nao_vinculado_cliente.append((r["numero_remessa"], x.name))
            cont["COMPROVANTE_CLIENTE_NAO_VINCULADO"] += 1
            continue
        if tipo != "DESCONHECIDO":
            cont["OUTRO_TIPO_RECONHECIDO"] += 1
            continue

        t = texto_pdf(x)
        if len(t) < MIN_CHARS:
            cont["SEM_TEXTO"] += 1
            continue

        cont["DESCONHECIDO_COM_TEXTO"] += 1
        residuo[grupo_de(x.name, t)].append((r["numero_remessa"], x.name, t))

print()
print("  por arquivo (nao por pasta, como antes)")
for k, v in cont.most_common():
    print("    %-34s %4d" % (k, v))

if nao_vinculado_cliente:
    print()
    print("=" * 78)
    print("COMPROVANTE DO CLIENTE NAO VINCULADO")
    print("=" * 78)
    for rem, nome in nao_vinculado_cliente:
        print("  %-18s %s" % (rem, nome))

if residuo:
    print()
    print("=" * 78)
    print("DESCONHECIDOS COM TEXTO, AGRUPADOS POR BANCO")
    print("=" * 78)
    for grupo, itens in sorted(residuo.items(), key=lambda kv: -len(kv[1])):
        print()
        print("  GRUPO %-14s %d arquivo(s), %d remessa(s)"
              % (grupo, len(itens), len({x[0] for x in itens})))
        rem, nome, t = itens[0]
        print("    ex : %s / %s" % (rem, nome[:46]))
        print("    txt: %s" % t[:380])
        if len(itens) > 1:
            print("    remessas: %s"
                  % ", ".join(sorted({x[0] for x in itens})[:10]))

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
n_cli = cont.get("COMPROVANTE_CLIENTE_NAO_VINCULADO", 0)
n_desc = cont.get("DESCONHECIDO_COM_TEXTO", 0)
if n_cli:
    print("  %d comprovante(s) do cliente na pasta sem vinculo. Falha de import." % n_cli)
else:
    print("  Nenhum comprovante do cliente ficou sem vinculo nas 755.")
if n_desc:
    print("  %d arquivo(s) com texto que o classificador nao identifica." % n_desc)
    print("  Veja os grupos: se o texto for de transferencia/PIX, falta regra.")
    print("  Se for fatura, termo ou boleto, o banco esta correto.")
else:
    print("  Nenhum arquivo com texto ficou sem identificacao.")

print()
print("fim. nada foi alterado.")
