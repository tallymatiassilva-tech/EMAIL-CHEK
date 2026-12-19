"""Estado final das tres remessas de fatura. Leitura apenas."""
import sys
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import database as db
from pathlib import Path

ALVOS = ("18226901055723", "18226901141285", "18226901149915")

with db.cursor() as c:
    c.execute("SELECT COUNT(*) AS n FROM reembolsos")
    total = dict(c.fetchone())["n"]
    c.execute("PRAGMA table_info(reembolsos)")
    cols = {dict(r)["name"] for r in c.fetchall()}

campos = ["numero_remessa", "status", "valor_guia", "caminho_guia",
          "caminho_comp_cliente", "motivo_incompleta"]
campos = [x for x in campos if x in cols]

print("=" * 78)
print("ESTADO FINAL")
print("=" * 78)
print("  total de remessas no banco : %d" % total)

with db.cursor() as c:
    c.execute("SELECT COUNT(*) AS n FROM reembolsos "
              "WHERE caminho_comp_cliente IS NOT NULL "
              "AND caminho_comp_cliente <> ''")
    print("  com comprovante do cliente : %d" % dict(c.fetchone())["n"])

with db.cursor() as c:
    c.execute("SELECT status, COUNT(*) AS n FROM reembolsos "
              "GROUP BY status ORDER BY n DESC")
    print()
    for r in c.fetchall():
        d = dict(r)
        print("  %-26s %4d" % (d["status"], d["n"]))

print()
print("=" * 78)
print("AS TRES REMESSAS DE FATURA")
print("=" * 78)
for rem in ALVOS:
    with db.cursor() as c:
        c.execute("SELECT %s FROM reembolsos WHERE numero_remessa=?"
                  % ", ".join(campos), (rem,))
        row = c.fetchone()
    if not row:
        print("  %s -> nao encontrada" % rem)
        continue
    d = dict(row)
    guia = (d.get("caminho_guia") or "").strip()
    tem_guia = bool(guia) and Path(guia).is_file() and d.get("valor_guia")
    print()
    print("  %s" % rem)
    print("    status        : %s" % d.get("status"))
    print("    guia legivel  : %s" % ("SIM" if tem_guia else "NAO"))
    print("    comp_cliente  : %s" % (d.get("caminho_comp_cliente") or "(vazio)"))
    print("    motivo        : %s" % (d.get("motivo_incompleta") or "(sem motivo)"))

print()
print("=" * 78)
print("LEITURA")
print("=" * 78)
print("  As duas sem guia deveriam estar INCOMPLETA com motivo.")
print("  Se estiverem AGUARDANDO sem motivo, saíram da fila de revisão")
print("  e precisam voltar para INCOMPLETA.")
print()
print("fim. nada foi alterado.")
