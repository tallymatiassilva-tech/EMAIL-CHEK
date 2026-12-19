"""Quebra os 59 por tipo REAL devolvido. Sem assumir nome de constante.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

POR QUE ESTE SCRIPT EXISTE
    O relatorio anterior mostrou OUTRO_TIPO_RECONHECIDO 59 e
    `arquivo com texto nao reconhecido 0`. Os dois nao podem estar
    certos ao mesmo tempo: o log da mesma execucao mostra varios PDFs
    classificados como desconhecido. A causa e que a comparacao usava
    a string "DESCONHECIDO", mas o classificador devolve
    "DOCUMENTO_DESCONHECIDO" - nomes diferentes, ramo errado.

    Este script nao compara com nenhuma string fixa. Ele imprime o
    Counter dos tipos crus devolvidos, entao o que estiver la e o que
    o classificador realmente retorna, sem interpretacao minha.

MOSTRA
    1. os tipos crus e suas contagens (a verdade sem filtro)
    2. o texto dos que contem DESCONHECIDO no nome, seja qual for
"""
import importlib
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
    import fitz as pymupdf

mod = importlib.import_module("document_classifier")
classificar = mod.classificar

MIN = 80
IGNORAR = {".venv", "venv", "__pycache__", ".git", "exportacoes"}


def texto_pdf(p):
    try:
        with pymupdf.open(p) as d:
            return re.sub(r"\s+", " ",
                          "\n".join(pg.get_text() for pg in d)).strip()
    except Exception:
        return ""


with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
        "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]


def p(r, col):
    return (r.get(col) or "").strip()


gravados = {Path(p(r, c)).name.lower() for r in regs
            for c in ("caminho_guia", "caminho_comp_jadlog",
                      "caminho_comp_cliente") if p(r, c)}

sem = [r for r in regs if not p(r, "caminho_comp_cliente")]

print("=" * 78)
print("TIPOS CRUS DEVOLVIDOS PELO CLASSIFICADOR")
print("=" * 78)

tipos = Counter()
desconhecidos = []
vistos = set()

for i, r in enumerate(sem, 1):
    if i % 150 == 0:
        print("  ... %d/%d" % (i, len(sem)))
    pasta = None
    for col in ("caminho_comp_jadlog", "caminho_guia"):
        if p(r, col):
            cand = Path(p(r, col)).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        continue
    for x in pasta.glob("*.pdf"):
        chave = str(x).lower()
        if chave in vistos:
            continue
        vistos.add(chave)
        if x.name.lower() in gravados:
            continue
        try:
            res = classificar(x)
        except Exception as e:
            tipos["ERRO: %s" % type(e).__name__] += 1
            continue
        tipo = res[0] if isinstance(res, tuple) else res
        tipos[str(tipo)] += 1
        if "DESCONHECIDO" in str(tipo).upper():
            t = texto_pdf(x)
            if len(t) >= MIN:
                desconhecidos.append((r["numero_remessa"], x.name, t))

print()
for k, v in tipos.most_common():
    marca = "  <-- NAO IDENTIFICADO" if "DESCONHECIDO" in k.upper() else ""
    print("  %-34s %4d%s" % (k, v, marca))

print()
print("=" * 78)
print("NAO IDENTIFICADOS COM TEXTO LEGIVEL - %d" % len(desconhecidos))
print("=" * 78)
for rem, nome, t in desconhecidos[:30]:
    print()
    print("  %s / %s" % (rem, nome[:52]))
    print("    %s" % t[:340])

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
n_desc = sum(v for k, v in tipos.items() if "DESCONHECIDO" in k.upper())
print("  tipos distintos devolvidos     : %d" % len(tipos))
print("  arquivos nao identificados     : %d" % n_desc)
print("  com texto legivel              : %d" % len(desconhecidos))
if n_desc:
    print()
    print("  Estes %d sao o residuo real de layout. Os textos acima dizem" % n_desc)
    print("  se falta regra de comprovante ou se o arquivo e de outro tipo.")
else:
    print()
    print("  Nenhum arquivo ficou sem identificacao.")

print()
print("fim. nada foi alterado.")
