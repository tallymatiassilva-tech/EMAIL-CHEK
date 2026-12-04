"""Verifica o resultado do reparo de pagamento agrupado."""
import collections
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png", "comprovante_cliente_*.pdf",
)
GRUPO = (
    "18121604864288", "18121604875291", "18121604883701", "18121604883720",
    "18121604888232", "18121604888950", "18121604896236", "18121604899700",
    "18121604915034", "18121604920635", "18121604920735", "18121604922539",
    "18121604926696", "18121604935245", "18121604936013",
)


def achar(pasta):
    for p in PADROES:
        achado = next(pasta.glob(p), None)
        if achado:
            return achado
    return None


registros = db.listar()
print("remessas no banco:", len(registros))

print()
print("por status:")
for s, n in collections.Counter(r.get("status") for r in registros).most_common():
    print("  %-30s %4d" % (str(s) + ":", n))

total = sum(float(r.get("valor_reembolso_cliente") or 0) for r in registros)
print()
print("valor reembolsado somado: %.2f" % total)

print()
print("=== as 15 reparadas ===")
soma = 0.0
for n in GRUPO:
    r = db.buscar_por_remessa(n)
    if not r:
        print("  %-16s NAO ENCONTRADA" % n)
        continue
    v = float(r.get("valor_reembolso_cliente") or 0)
    soma += v
    print("  %-16s %-20s %9.2f  motivo: %s"
          % (n, r.get("status"), v, (r.get("motivo_incompleta") or "-")[:34]))
print("  soma do grupo: %.2f (esperado 4066.76)" % soma)

print()
print("=== com comprovante na pasta e valor vazio no banco ===")
achou = False
for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not pasta.is_dir():
        continue
    reg = db.buscar_por_remessa(pasta.name)
    if not reg or not reg.get("caminho_comp_cliente"):
        continue
    if reg.get("valor_reembolso_cliente") is None:
        achou = True
        print("  %-16s %-20s comprovante: %s"
              % (pasta.name, reg.get("status"), (achar(pasta) or Path("-")).name[:40]))
if not achou:
    print("  nenhuma")

print()
print("=== INCOMPLETA que ainda tem comprovante do cliente ===")
restantes = []
for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not pasta.is_dir():
        continue
    reg = db.buscar_por_remessa(pasta.name)
    if not reg or reg.get("status") != "INCOMPLETA":
        continue
    if reg.get("caminho_comp_cliente") or achar(pasta):
        restantes.append(pasta.name)
print("  total:", len(restantes))
for n in restantes[:20]:
    print("   ", n)
