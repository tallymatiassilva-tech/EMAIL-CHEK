"""Planilhas em lote: conteudo, cobertura e impacto no valor esperado.

1. Os 45 arquivos sao identicos entre si ou cada um tem conteudo proprio?
2. Estrutura de cada conteudo distinto: abas, colunas, primeiras linhas.
3. Quais remessas cada planilha cita.
4. Cruzamento: remessas citadas x pastas que receberam o arquivo.
5. Quantas remessas tem valor_reembolso_esperado preenchido.
6. Fonte de extrair_linhas_planilha e como carga_v5 usa.

Somente leitura.
"""
import hashlib
import re
from collections import defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

EXT = (".xlsx", ".xls", ".csv")


def h(arq):
    try:
        return hashlib.sha256(arq.read_bytes()).hexdigest()[:16]
    except OSError:
        return "?"


print("=" * 72)
print("1. OS 45 ARQUIVOS: IDENTICOS OU DISTINTOS?")
print("=" * 72)
grupos = defaultdict(list)
for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if f.is_file() and f.suffix.lower() in EXT:
            grupos[(f.name.lower(), h(f))].append(pasta.name)

print("  pares (nome, hash) distintos:", len(grupos))
for (nome, hash_), pastas in sorted(grupos.items(),
                                    key=lambda kv: -len(kv[1]))[:12]:
    print("    %-22s %-18s %2d pasta(s)" % (nome[:22], hash_, len(pastas)))

print()
print("=" * 72)
print("2. ESTRUTURA DE CADA CONTEUDO DISTINTO")
print("=" * 72)
import openpyxl

vistos = {}
for (nome, hash_), pastas in grupos.items():
    if hash_ in vistos:
        continue
    exemplo = None
    for p in pastas:
        arq = Path(PASTA_ANEXOS_PADRAO) / p / nome
        if arq.is_file():
            exemplo = arq
            break
    if exemplo is None:
        continue
    vistos[hash_] = exemplo
    try:
        wb = openpyxl.load_workbook(exemplo, read_only=True, data_only=True)
    except Exception as e:
        print("  %s -> erro: %s" % (exemplo.name, e))
        continue
    print()
    print("  %s  hash=%s  (%d pasta(s))" % (exemplo.name, hash_, len(pastas)))
    print("    abas:", wb.sheetnames[:6])
    ws = wb[wb.sheetnames[0]]
    linhas = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        linhas.append(row)
        if i >= 4:
            break
    for i, row in enumerate(linhas):
        celulas = [str(c)[:18] if c is not None else "" for c in row[:8]]
        print("    L%d | %s" % (i + 1, " | ".join(celulas)))
    wb.close()

print()
print("=" * 72)
print("3. REMESSAS CITADAS E COBERTURA DAS PASTAS")
print("=" * 72)
PADRAO = re.compile(r"\b(\d{14})\b")
for hash_, exemplo in list(vistos.items())[:4]:
    try:
        from excel_reader import extrair_linhas_planilha
        linhas = extrair_linhas_planilha(exemplo) or []
    except Exception as e:
        print("  %s -> extrair_linhas_planilha falhou: %s" % (exemplo.name, e))
        continue
    remessas = set()
    for l in linhas:
        for v in l.values():
            remessas.update(PADRAO.findall(str(v or "")))
    pastas_do_hash = {p for (n, hh), ps in grupos.items()
                      if hh == hash_ for p in ps}
    cobertas = remessas & pastas_do_hash
    print()
    print("  %s" % exemplo.name)
    print("    linhas lidas      :", len(linhas))
    print("    remessas citadas  :", len(remessas))
    print("    pastas com o arq  :", len(pastas_do_hash))
    print("    citadas e cobertas:", len(cobertas),
          " <- chegaram na pasta certa")
    print("    citadas SEM arq   :", len(remessas - pastas_do_hash),
          " <- nunca receberam")

print()
print("=" * 72)
print("4. VALOR ESPERADO NO BANCO")
print("=" * 72)
with db.cursor() as cur:
    cur.execute("PRAGMA table_info(reembolsos)")
    cols = {r["name"] for r in cur.fetchall()}
tem = "valor_reembolso_esperado" in cols
print("  coluna valor_reembolso_esperado existe?", tem)
if tem:
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM reembolsos")
        total = cur.fetchone()["n"]
        cur.execute(
            "SELECT COUNT(*) AS n FROM reembolsos "
            "WHERE valor_reembolso_esperado IS NOT NULL")
        preench = cur.fetchone()["n"]
    print("  remessas          :", total)
    print("  com valor esperado:", preench)
    print("  sem valor esperado:", total - preench)

print()
print("=" * 72)
print("5. COMO O carga_v5 USA A PLANILHA")
print("=" * 72)
arq = Path("carga_v5.py")
if arq.is_file():
    linhas = arq.read_text(encoding="utf-8-sig",
                           errors="ignore").splitlines()
    for i in range(148, min(215, len(linhas))):
        t = linhas[i].rstrip()
        if t.strip() and not t.strip().startswith("#"):
            print("%5d | %s" % (i + 1, t[:80]))
