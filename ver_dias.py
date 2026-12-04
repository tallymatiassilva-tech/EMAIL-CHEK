import openpyxl
from pathlib import Path
import export_excel as ex

p = sorted(Path(ex.PASTA_EXPORTACAO).glob("*.xlsx"),
           key=lambda x: x.stat().st_mtime)[-1]
ws = openpyxl.load_workbook(p, data_only=True)["Reembolsos"]
cab = [c.value for c in ws[1]]
linha = list(ws.iter_rows(min_row=2, max_row=2, values_only=True))[0]

print("arquivo:", p.name)
for titulo in ("Vencimento", "Data Pgto Jadlog", "Data Reembolso",
               "Dias", "Reembolso Cliente"):
    if titulo in cab:
        print("  %-18s %r" % (titulo, linha[cab.index(titulo)]))
