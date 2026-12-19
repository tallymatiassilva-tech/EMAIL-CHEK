import csv
import sqlite3
from pathlib import Path
import config

COLS = ("numero_remessa", "tipo_documento", "valor", "data_documento",
        "cnpj", "nome_pagador", "autenticacao", "referencia", "caminho_arquivo")

con = sqlite3.connect(Path(config.DB_PATH))
con.row_factory = sqlite3.Row
rows = con.execute(
    "SELECT * FROM comprovantes ORDER BY numero_remessa, tipo_documento").fetchall()
con.close()

saida = Path("comprovantes.csv")
with saida.open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(COLS)
    for r in rows:
        w.writerow(["" if r[c] is None else r[c] for c in COLS])

print("gravado:", saida.resolve())
print("linhas:", len(rows))
