"""Sonda 3: trechos que faltam e plano de reparo do agrupamento.

Uso:
    python sonda_agrupamento3.py
"""
import hashlib
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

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


def assinaturas(arquivo, filtro=()):
    p = Path(arquivo)
    print("=" * 78)
    print("FUNCOES DE", arquivo)
    print("=" * 78)
    if not p.is_file():
        print("  nao encontrado")
        print()
        return
    for i, l in enumerate(
        p.read_text(encoding="utf-8-sig", errors="ignore").splitlines(), 1
    ):
        if l.startswith("def ") and (not filtro or any(f in l for f in filtro)):
            print("%5d | %s" % (i, l.strip()[:110]))
    print()


print("### 1. PLANO DE REPARO (somente leitura) ###")
print()

soma = 0.0
total_cliente = 0.0
for n in GRUPO:
    r = db.buscar_por_remessa(n)
    if not r:
        continue
    guia = r.get("valor_guia") or r.get("valor_pago_jadlog") or 0
    soma += float(guia)
    total_cliente += float(r.get("valor_reembolso_cliente") or 0)

print("  remessas no grupo        :", len(GRUPO))
print("  soma das guias           : %.2f" % soma)
print("  soma gravada hoje        : %.2f  <- inflado" % total_cliente)
print("  inflacao no total        : %.2f" % (total_cliente - soma))
print("  valor do comprovante     : 4066.76")
print("  fechamento               : %.2f" % abs(soma - 4066.76))
print()
print("  plano: gravar valor_reembolso_cliente = valor_guia em cada uma")
print("         total passaria a ser %.2f" % soma)
print()
print("  data do comprovante lida :",
      db.buscar_por_remessa(GRUPO[0]).get("data_reembolso_cliente"))
print()

print()
assinaturas("pipeline.py", ("aplicar_correcoes", "reprocessar", "processar_remessa"))
trecho("conciliation_engine.py", 489, 594)
trecho("persistence.py", 347, 449)
