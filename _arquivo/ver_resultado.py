import sqlite3
from pathlib import Path

con = sqlite3.connect(Path("reembolsos_v5.db"))
con.row_factory = sqlite3.Row

for a in con.execute("SELECT id, nome_original, tipo_documento FROM arquivo ORDER BY nome_original"):
    campos = con.execute("""
        SELECT campo, valor_texto, valor_num, valor_data
          FROM arquivo_campo WHERE arquivo_id = ? ORDER BY campo
    """, (a["id"],)).fetchall()
    print(f"\n=== {a['nome_original']}  [{a['tipo_documento']}]  {len(campos)} campo(s)")
    for r in campos:
        v = r["valor_texto"] or r["valor_data"]
        if v is None and r["valor_num"] is not None:
            v = f"{r['valor_num']/100:.2f}"
        print(f"   {r['campo']:<28} {v}")

print("\n--- layout_treinado no banco do app ---")
app = sqlite3.connect(Path("data/reembolsos.db"))
for r in app.execute("SELECT tipo_documento, nome_layout, taxa_acerto, confirmacoes FROM layout_treinado"):
    print("  ", r)
print("  (vazio = nenhum layout aprendido ainda)")
