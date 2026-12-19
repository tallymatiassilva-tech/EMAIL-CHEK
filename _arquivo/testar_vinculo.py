"""Testa se o comprovante de uma remessa pertence a outra remessa.

LE SOMENTE. Nao altera banco nem arquivo.

Para cada remessa em que valor_pago_jadlog > valor_guia, procura outra
remessa do MESMO tomador cujo valor_guia seja igual ao valor pago.
Se encontrar, o comprovante provavelmente esta anexado na pasta errada.

USO
    python testar_vinculo.py
"""
import sys

import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

TOL = 0.01


def num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except (TypeError, ValueError):
        return None


def brl(v):
    return "-" if v is None else ("%.2f" % v).replace(".", ",")


with db.cursor() as c:
    c.execute("SELECT numero_remessa FROM lote_remessas")
    em_lote = {str(x["numero_remessa"]) for x in c.fetchall()}
    c.execute(
        "SELECT numero_remessa, tomador, cliente, status, valor_guia, "
        "valor_pago_jadlog FROM reembolsos ORDER BY numero_remessa"
    )
    regs = [dict(x) for x in c.fetchall()]

for r in regs:
    r["guia"] = num(r.get("valor_guia"))
    r["pago"] = num(r.get("valor_pago_jadlog"))
    r["chave"] = (r.get("tomador") or r.get("cliente") or "").strip()
    r["em_lote"] = str(r["numero_remessa"]) in em_lote

casos = [
    r for r in regs
    if r["guia"] is not None and r["pago"] is not None
    and r["pago"] > r["guia"] + TOL
]

print("=" * 76)
print("COMPROVANTE APONTANDO PARA OUTRA REMESSA")
print("=" * 76)
print("%d caso(s) com comprovante maior que a guia" % len(casos))

confirmados = 0
for r in casos:
    print()
    print("-" * 76)
    print("remessa %s  %s" % (r["numero_remessa"], r["status"]))
    print("  tomador     : %s" % (r["chave"] or "(vazio)"))
    print("  guia        : R$ %s" % brl(r["guia"]))
    print("  pago Jadlog : R$ %s" % brl(r["pago"]))
    print("  excesso     : R$ %s" % brl(round(r["pago"] - r["guia"], 2)))

    if not r["chave"]:
        print("  VEREDITO    : tomador vazio, nao da para buscar par")
        continue

    # Outra remessa do mesmo tomador cuja guia bate com o valor pago
    pares = [
        o for o in regs
        if o["numero_remessa"] != r["numero_remessa"]
        and o["chave"] == r["chave"]
        and o["guia"] is not None
        and abs(o["guia"] - r["pago"]) <= TOL
    ]

    if not pares:
        print("  VEREDITO    : nenhuma remessa do mesmo tomador com "
              "guia de R$ %s" % brl(r["pago"]))
        print("                agrupamento real ou valor lido errado")
        continue

    confirmados += 1
    print("  VEREDITO    : %d candidata(s) a dona do comprovante" % len(pares))
    for o in pares:
        marca = " [ja em lote]" if o["em_lote"] else ""
        print("     %-16s guia R$ %-10s %-22s%s"
              % (o["numero_remessa"], brl(o["guia"]),
                 (o["status"] or "")[:22], marca))

print()
print("=" * 76)
print("casos com par encontrado: %d de %d" % (confirmados, len(casos)))
print("=" * 76)
