# cnpj_check.py — o CNPJ extraido da guia identifica a remessa?
import sqlite3
from pathlib import Path

con = sqlite3.connect(Path(__file__).resolve().parent / "reembolsos_v5.db")
con.row_factory = sqlite3.Row

print("=== CNPJ DAS GUIAS ===")
linhas = list(
    con.execute("""
    SELECT ac.valor_texto AS cnpj, COUNT(DISTINCT ac.arquivo_id) AS guias
      FROM arquivo_campo ac
     WHERE ac.campo = 'cnpj' AND ac.valor_texto IS NOT NULL
     GROUP BY 1 ORDER BY guias DESC
""")
)

total = sum(r["guias"] for r in linhas)
print(f"  guias com CNPJ: {total}")
print(f"  CNPJs distintos: {len(linhas)}")
for r in linhas[:10]:
    print(f"  {r['cnpj']}  ->  {r['guias']} guia(s)")

if linhas:
    maior = linhas[0]["guias"]
    pct = maior / total * 100 if total else 0
    print(f"\n  CNPJ mais frequente cobre {pct:.0f}% das guias")
    if pct > 50:
        print("  SINAL DE ALERTA: parece emitente, nao contribuinte.")
        print("  Nao use CNPJ como chave de alocacao.")
    elif len(linhas) >= total * 0.9:
        print("  BOM: quase um CNPJ por guia, serve como chave.")
    else:
        print("  AMBIGUO: parte das guias compartilha CNPJ.")
        print("  Alocacao vai precisar de outra ancora (valor + data).")
