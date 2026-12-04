"""Confere a atribuicao das cinco e o estado final do acervo.

1. Historico de conciliacao de cada uma: camada e valor quitado.
2. Quantos itens foram quitados por evento (agrupamento ou individual).
3. Distribuicao atual de status.
"""
from collections import Counter

import database as db
import persistence

ALVOS = [
    "18170500879259", "18170500879431", "18170500879427",
    "18170500879144", "18170500877761",
]

print("=" * 76)
print("1. HISTORICO DAS CINCO")
print("=" * 76)
for remessa in ALVOS:
    reg = db.buscar_por_remessa(remessa) or {}
    print()
    print("%s | %s | score %s"
          % (remessa, reg.get("status"), reg.get("score")))
    print("  cliente :", reg.get("cliente"))
    print("  valores : guia %s | jadlog %s | cliente %s"
          % (reg.get("valor_guia"),
             reg.get("valor_pago_jadlog"),
             reg.get("valor_reembolso_cliente")))
    try:
        hist = persistence.historico_remessa(remessa) or []
    except Exception as e:
        print("  historico indisponivel:", e)
        continue
    if not hist:
        print("  nenhum evento")
        continue
    for ev in hist[-2:]:
        print("  %s -> %s | camada %s | quitado %s | dif %s"
              % (ev.get("status_anterior"), ev.get("status_novo"),
                 ev.get("camada"), ev.get("valor_quitado"),
                 ev.get("diferenca")))
        print("     motivo: %s" % str(ev.get("motivo") or "")[:56])

print()
print("=" * 76)
print("2. DISTRIBUICAO ATUAL")
print("=" * 76)
contagem = Counter(r.get("status") for r in db.listar())
total = 0
for st, n in contagem.most_common():
    print("  %-24s %4d" % (st, n))
    total += n
print("  %-24s %4d" % ("TOTAL", total))

soma = sum(
    float(r.get("valor_reembolso_cliente") or 0)
    for r in db.listar()
)
print()
print("  soma de valor_reembolso_cliente: %.2f" % soma)
