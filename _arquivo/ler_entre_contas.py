"""Leitura da modalidade 'Entre contas correntes BB'.

1. Texto do PDF linha por linha.
2. Teste das regras propostas contra esse texto - nada e gravado.
3. Classificacao atual e sinais do classificador.
4. Confirmacao de que a linha de 760,02 e total.

Somente leitura.
"""
import re
from pathlib import Path

from config import PASTA_ANEXOS_PADRAO
from ocr_engine import extrair_texto

ARQ = next(Path(PASTA_ANEXOS_PADRAO).glob("*/jadlog81826112026 (1).pdf"))
texto = extrair_texto(ARQ) or ""
linhas = [l.rstrip() for l in texto.splitlines()]

print("=" * 70)
print("1. TEXTO LINHA POR LINHA")
print("=" * 70)
for i, l in enumerate(linhas):
    if l.strip():
        print("%3d | %s" % (i, l[:76]))

print()
print("=" * 70)
print("2. REGRAS PROPOSTAS APLICADAS NESTE PDF")
print("=" * 70)

# valor: "Valor   760,02"
mv = re.search(r"valor\s*:?\s*(?:\n\s*)?([\d.]*\d,\d{2})", texto, re.I)
print("  valor_reembolso     :", mv.group(1) if mv else None)

# data pelo rotulo
md = re.search(r"data\s*:?\s*(?:\n\s*)?(\d{2}/\d{2}/\d{4})", texto, re.I)
print("  data (rotulo Data)  :", md.group(1) if md else None)

# data pelo carimbo do cabecalho
mc = re.search(r"\b(\d{2}/\d{2}/\d{4})\s+\d{2}:\d{2}:\d{2}\b", texto)
print("  data (cabecalho)    :", mc.group(1) if mc else None)

# pagador: bloco Debitado -> Nome
pagador = None
for i, l in enumerate(linhas):
    if re.search(r"\bdebitado\b", l, re.I):
        for j in range(i + 1, min(i + 4, len(linhas))):
            m = re.search(r"nome\s*(.+)", linhas[j], re.I)
            if m and m.group(1).strip():
                pagador = m.group(1).strip()
                break
        break
print("  nome_pagador        :", pagador)

# autenticacao: codigo do cabecalho
ma = re.search(r"^\s*([A-Z]\d{10,})\s*$", texto, re.M)
print("  autenticacao        :", ma.group(1) if ma else None)

# cnpj no documento
print("  cnpj encontrado     :", re.findall(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", texto)[:2] or "nenhum")

print()
print("=" * 70)
print("3. CLASSIFICACAO ATUAL")
print("=" * 70)
from document_classifier import classificar
tipo, score = classificar(ARQ)
print("  classificar() ->", tipo, score)

import document_classifier as dc
import inspect
fonte = inspect.getsource(dc)
print("  sinais que o classificador conhece (amostra):")
n = 0
for l in fonte.splitlines():
    b = l.strip()
    if re.search(r'"(pix|comprovante|transfer|entre contas|debitado|creditado)', b, re.I):
        print("    " + b[:72])
        n += 1
        if n >= 12:
            break

print()
print("=" * 70)
print("4. A LINHA DE 760,02 E TOTAL?")
print("=" * 70)
import openpyxl
planilha = next(Path(PASTA_ANEXOS_PADRAO).glob("*/junto.xlsx"))
wb = openpyxl.load_workbook(planilha, read_only=True, data_only=True)
ws = wb[wb.sheetnames[0]]
dados = list(ws.iter_rows(values_only=True))
wb.close()
cab = [str(c or "").strip().upper() for c in dados[0]]
i_r, i_v, i_e = cab.index("REMESSA"), cab.index("VALOR"), cab.index("EMAIL")

com_remessa = [r for r in dados[1:] if len(r) > i_r and str(r[i_r] or "").strip()]
sem_remessa = [r for r in dados[1:] if not (len(r) > i_r and str(r[i_r] or "").strip())]
soma = sum(float(r[i_v]) for r in com_remessa
           if isinstance(r[i_v], (int, float)))
print("  linhas com remessa :", len(com_remessa))
print("  soma dessas linhas : R$ %.2f" % soma)
print("  linhas sem remessa :", len(sem_remessa))
for r in sem_remessa:
    print("     valor da linha  : R$ %s" % (r[i_v] if len(r) > i_v else "?"))
print("  soma == linha sem remessa?",
      any(isinstance(r[i_v], (int, float)) and abs(float(r[i_v]) - soma) < 0.01
          for r in sem_remessa))
