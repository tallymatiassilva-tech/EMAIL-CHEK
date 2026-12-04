from datetime import datetime
from pathlib import Path

import openpyxl
import export_excel as ex

pasta = Path(ex.PASTA_EXPORTACAO)
arqs = sorted(pasta.glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
if not arqs:
    raise SystemExit("nenhum .xlsx em %s" % pasta)

alvo = arqs[0]
print("arquivo:", alvo.name)
print("gerado :", datetime.fromtimestamp(alvo.stat().st_mtime).strftime("%d/%m/%Y %H:%M"))
print()

wb = openpyxl.load_workbook(alvo, data_only=True)
print("abas:", wb.sheetnames)
ws = wb["Reembolsos"] if "Reembolsos" in wb.sheetnames else wb[wb.sheetnames[0]]

cab = [c.value for c in ws[1]]
dados = list(ws.iter_rows(min_row=2, values_only=True))
print("colunas na planilha:", len(cab))
print("linhas de dados:", len(dados))
print()

extra = [c for c in cab if c not in [t for _, t, _ in ex.COLUNAS]]
if extra:
    print("colunas fora de COLUNAS:", extra)
    print()

print("=== %d colunas de COLUNAS ===" % len(ex.COLUNAS))
sem_coluna, vazias = [], []
for i, (campo, titulo, _) in enumerate(ex.COLUNAS, 1):
    if titulo not in cab:
        sem_coluna.append(titulo)
        print("  %2d %-28s %-26s FALTA NA PLANILHA" % (i, campo, titulo))
        continue
    idx = cab.index(titulo)
    n = sum(1 for r in dados if idx < len(r) and r[idx] not in (None, ""))
    if n == 0:
        vazias.append(campo)
        estado = "VAZIA"
    elif n == len(dados):
        estado = "ok"
    else:
        estado = "parcial"
    print("  %2d %-28s %-26s %d/%d  %s" % (i, campo, titulo, n, len(dados), estado))

print()
print("colunas ausentes:", sem_coluna or "nenhuma")
print("colunas vazias  :", vazias or "nenhuma")
