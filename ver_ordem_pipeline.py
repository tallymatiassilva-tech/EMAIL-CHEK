"""Ordem entre escolha e extracao no pipeline. Leitura estatica, sem OCR.

POR QUE
    _primeiro(documentos, tipo) nao recebe valor, e o bloco anterior mostrou
    que os valores extraidos NAO ficam guardados na lista de documentos.
    Entao a escolha por valor so e possivel se a guia ja tiver sido
    extraida antes da linha 755.

    Dependendo da ordem, o patch e de 5 linhas ou de 40.
"""
import re
from pathlib import Path

import database as db

ALVO = Path("pipeline.py")
linhas = ALVO.read_text(encoding="utf-8-sig", errors="ignore").split("\n")

print("=" * 74)
print("1. ONDE A LISTA documentos E MONTADA")
print("=" * 74)
for i, l in enumerate(linhas, 1):
    if re.search(r'documentos\s*=\s*\[|documentos\.append|\["tipo"\]\s*=', l):
        print("  L%-5d %s" % (i, l.strip()[:80]))

print()
print("=" * 74)
print("2. ONDE A EXTRACAO ACONTECE")
print("=" * 74)
for i, l in enumerate(linhas, 1):
    if re.search(r"extrair_por_tipo|extrair\(", l):
        print("  L%-5d %s" % (i, l.strip()[:80]))

print()
print("=" * 74)
print("3. REGIAO DAS ESCOLHAS (L730 a L800)")
print("=" * 74)
for i in range(729, min(800, len(linhas))):
    t = linhas[i].rstrip()
    if t.strip():
        marca = "  " if i < 753 or i > 756 else "->"
        print("  %sL%-5d %s" % (marca, i + 1, t[:82]))

print()
print("=" * 74)
print("4. AS 11 COM PAGO DIFERENTE DA GUIA")
print("=" * 74)
print("  (para dimensionar o corretor retroativo - nao altera nada)")
with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, valor_guia, valor_pago_jadlog, "
        "caminho_comp_jadlog FROM reembolsos "
        "WHERE valor_pago_jadlog IS NOT NULL AND valor_guia IS NOT NULL "
        "AND ABS(valor_pago_jadlog - valor_guia) > 0.02 "
        "ORDER BY numero_remessa")
    for r in cur.fetchall():
        arq = Path(r["caminho_comp_jadlog"] or "").name or "(sem caminho)"
        print("  %-16s guia %7.2f | pago %7.2f | %s"
              % (r["numero_remessa"], r["valor_guia"],
                 r["valor_pago_jadlog"], arq[:34]))
