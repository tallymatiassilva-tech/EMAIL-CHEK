from pathlib import Path
import openpyxl
import export_excel as ex

pasta = Path(ex.PASTA_EXPORTACAO)
arqs = sorted(pasta.glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)[:2]
if len(arqs) < 2:
    raise SystemExit("preciso de dois .xlsx para comparar")

CAMPOS = ["uf", "autenticacao_cliente", "id_transacao_cliente",
          "autenticacao_jadlog", "nosso_numero_jadlog"]
titulos = {c: t for c, t, _ in ex.COLUNAS}

for arq in reversed(arqs):
    ws = openpyxl.load_workbook(arq, data_only=True)["Reembolsos"]
    cab = [c.value for c in ws[1]]
    linha = list(ws.iter_rows(min_row=2, max_row=2, values_only=True))[0]
    print(arq.name)
    for campo in CAMPOS:
        t = titulos[campo]
        v = linha[cab.index(t)] if t in cab else "(sem coluna)"
        print("   %-22s %s" % (campo, v if v not in (None, "") else "(vazio)"))
    print()
