"""Sonda 2: campos reais das 15 e o codigo que filtra as pendentes.

Uso:
    python sonda_agrupamento2.py
"""
import json
from pathlib import Path

import database as db

GRUPO = (
    "18121604864288", "18121604875291", "18121604883701", "18121604883720",
    "18121604888232", "18121604888950", "18121604896236", "18121604899700",
    "18121604915034", "18121604920635", "18121604920735", "18121604922539",
    "18121604926696", "18121604935245", "18121604936013",
)


def trecho(arquivo, de, ate):
    p = Path(arquivo)
    print("=" * 78)
    print("%s  L%d-%d" % (arquivo, de, ate))
    print("=" * 78)
    if not p.is_file():
        print("  arquivo nao encontrado")
        print()
        return
    linhas = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    for i in range(max(0, de - 1), min(ate, len(linhas))):
        print("%5d | %s" % (i + 1, linhas[i]))
    print()


def resumo_estado(reg):
    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return "(ilegivel)"
    if not isinstance(bruto, dict):
        return "(vazio)"
    partes = []
    for arq, campos in bruto.items():
        if not isinstance(campos, dict):
            continue
        ruins = [c for c, e in campos.items()
                 if not str(e or "").lower().startswith("ok")]
        if ruins:
            partes.append("%s: %s" % (Path(str(arq)).name[:22], ",".join(ruins)))
    return " | ".join(partes)[:150] or "(todos ok)"


print("=== campos reais das 15 remessas do grupo ===")
print("%-16s %-20s %-18s %-18s %-9s" %
      ("REMESSA", "STATUS", "CNPJ_COMPROVANTE", "CNPJ_CLIENTE", "VALOR"))
print("-" * 86)

for n in GRUPO:
    r = db.buscar_por_remessa(n)
    if not r:
        print("%-16s nao esta no banco" % n)
        continue
    print("%-16s %-20s %-18s %-18s %-9s"
          % (n, r.get("status"),
             r.get("cnpj_comprovante") or "(vazio)",
             r.get("cnpj_cliente") or "(vazio)",
             r.get("valor_reembolso_cliente")))

print()
print("=== motivo_incompleta e campos_estado ===")
for n in GRUPO:
    r = db.buscar_por_remessa(n)
    if not r:
        continue
    print()
    print(n)
    print("  motivo_incompleta :", (r.get("motivo_incompleta") or "(vazio)")[:140])
    print("  esperado / pago   :", r.get("valor_reembolso_esperado"),
          "/", r.get("valor_pago_jadlog"))
    print("  estado            :", resumo_estado(r))

print()
print()
trecho("database.py", 384, 403)
trecho("conciliation_engine.py", 629, 677)
trecho("conciliation_engine.py", 263, 334)
trecho("conciliation_engine.py", 440, 470)
