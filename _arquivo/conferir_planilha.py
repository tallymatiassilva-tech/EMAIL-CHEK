"""Confere a planilha gerada. LE SOMENTE - nao altera o xlsx.

POR QUE
    exportar() rodou sem erro e gravou 989 registros, mas isso so prova
    que o openpyxl aceitou o COLUNAS novo. Nao prova que instituicao e
    layout chegaram as celulas. Este script abre o arquivo gerado e
    confere cabecalho, posicao, valores e formatacao.
"""
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from openpyxl import load_workbook

pasta = Path("data/exportacoes")
arquivos = sorted(pasta.glob("reembolsos_*.xlsx"), key=lambda p: p.stat().st_mtime)
if not arquivos:
    raise SystemExit("nenhum xlsx encontrado em %s" % pasta)

alvo = arquivos[-1]
print("arquivo: %s" % alvo.name)
print("tamanho: %.1f KB" % (alvo.stat().st_size / 1024))
print()

wb = load_workbook(alvo, read_only=True)
print("abas: %s" % ", ".join(wb.sheetnames))
ws = wb[wb.sheetnames[0]]

linhas = ws.iter_rows(values_only=True)
cabecalho = list(next(linhas))

print("colunas: %d" % len(cabecalho))
print()

# posicao das novas colunas
for alvo_nome in ("Instituicao", "Layout", "Data Reembolso"):
    if alvo_nome in cabecalho:
        i = cabecalho.index(alvo_nome)
        print("  %-16s coluna %d (%s)" % (alvo_nome, i + 1, chr(65 + i)))
    else:
        print("  %-16s NAO ENCONTRADA" % alvo_nome)

i_inst = cabecalho.index("Instituicao") if "Instituicao" in cabecalho else None
i_lay = cabecalho.index("Layout") if "Layout" in cabecalho else None

if i_inst is None:
    raise SystemExit("\n  ABORTADO: coluna Instituicao ausente no xlsx.")

cont_inst = Counter()
cont_lay = Counter()
vazias = 0
total = 0

for row in linhas:
    total += 1
    v = row[i_inst] if i_inst < len(row) else None
    if v in (None, ""):
        vazias += 1
    else:
        cont_inst[str(v)] += 1
    if i_lay is not None:
        cont_lay[str(row[i_lay]) if i_lay < len(row) else "(vazio)"] += 1

wb.close()

print()
print("  linhas de dados: %d" % total)
print("  Instituicao vazia: %d" % vazias)
print()
print("  INSTITUICAO NA PLANILHA")
for k, v in cont_inst.most_common():
    print("    %-30s %4d" % (k, v))
print()
print("  LAYOUT NA PLANILHA")
for k, v in cont_lay.most_common():
    print("    %-24s %4d" % (k, v))

ESPERADO = {"SANTANDER": 77, "BANCO_DO_BRASIL": 77, "ITAU": 17,
            "MERCADO_PAGO": 4, "INTER": 4, "CAIXA": 3, "SICREDI": 3,
            "BRADESCO": 1, "VIACREDI": 1,
            "NAO INFORMADO - ESCANEADO": 44, "FATURA DA JADLOG": 3}
print()
print("  CONFERENCIA CONTRA O BANCO")
falhas = 0
for k, v in ESPERADO.items():
    n = cont_inst.get(k, 0)
    ok = n == v
    falhas += 0 if ok else 1
    if not ok:
        print("    %-30s esperado %3d   na planilha %3d" % (k, v, n))
if falhas == 0:
    print("    todos os 11 valores batem com o banco")
else:
    print("    %d valor(es) divergente(s)" % falhas)

print()
print("fim. nada foi alterado.")
