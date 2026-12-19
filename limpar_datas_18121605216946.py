"""Limpa os 4 rotulos gravados no lugar das datas em 18121605216946."""
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"

REM = "18121605216946"
CAMPOS = ["data_emissao", "data_vencimento",
          "data_pagamento_jadlog", "data_reembolso_cliente"]

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
r = con.execute("SELECT * FROM reembolsos WHERE numero_remessa = ?",
                (REM,)).fetchone()
if not r:
    raise SystemExit("remessa %s nao encontrada" % REM)

print("antes:")
for c in CAMPOS:
    print("  %-26s %r" % (c, r[c]))

sets = ", ".join("%s = NULL" % c for c in CAMPOS)
con.execute("UPDATE reembolsos SET %s WHERE numero_remessa = ?" % sets, (REM,))
con.commit()
print()
print("gravado: campos de data anulados em %s" % REM)

r2 = con.execute("SELECT * FROM reembolsos WHERE numero_remessa = ?",
                 (REM,)).fetchone()
print("depois:")
for c in CAMPOS:
    print("  %-26s %r" % (c, r2[c]))
print()
print("  A celula passa a mostrar NAO LIDO, em vez do rotulo do PDF.")
print("  Reprocessar a remessa reextrai os valores do documento.")
con.close()
