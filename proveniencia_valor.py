"""Mostra o texto bruto do estado de valor e data nas INCOMPLETA.

'baixa' pode significar leitura por rotulo com confianca menor OU
fallback (ex.: maior valor seguro). No fallback o numero pode ter sido
escolhido por heuristica e coincidir com a guia sem ter sido lido no
campo certo. Antes de aceitar valor em baixa confianca como lido, e
preciso saber de onde ele veio.

Somente leitura.
"""
import collections
import json
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png", "comprovante_cliente_*.pdf",
)
TOL = 0.02


def achar(pasta):
    for p in PADROES:
        a = next(pasta.glob(p), None)
        if a:
            return a
    return None


def estados_de(reg, nome):
    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return {}
    if not isinstance(bruto, dict):
        return {}
    alvo = (nome or "").lower()
    sem = alvo.replace("comprovante_cliente_", "", 1)
    for chave, valor in bruto.items():
        c = str(chave).lower()
        if c == alvo or c == sem or (alvo and (c in alvo or alvo in c)):
            return valor if isinstance(valor, dict) else {}
    return {}


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


cont_valor = collections.Counter()
cont_data = collections.Counter()
coin = []

for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not pasta.is_dir():
        continue
    reg = db.buscar_por_remessa(pasta.name)
    if not reg or reg.get("status") != "INCOMPLETA":
        continue
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue

    campos = estados_de(reg, Path(str(caminho)).name)
    if not campos:
        arq = achar(pasta)
        campos = estados_de(reg, arq.name) if arq else {}

    ev = str(campos.get("valor_reembolso") or "(sem chave)")
    ed = str(campos.get("data_reembolso") or "(sem chave)")
    cont_valor[ev] += 1
    cont_data[ed] += 1

    v = num(reg.get("valor_reembolso_cliente"))
    g = num(reg.get("valor_guia")) or num(reg.get("valor_pago_jadlog"))
    if v is not None and g is not None and abs(v - g) <= TOL:
        if not ev.lower().startswith("ok"):
            coin.append((pasta.name, ev, v, g))

print("=" * 78)
print("ESTADO BRUTO DE valor_reembolso")
print("=" * 78)
for k, n in cont_valor.most_common():
    print("  %3d  %s" % (n, k[:88]))

print()
print("=" * 78)
print("ESTADO BRUTO DE data_reembolso")
print("=" * 78)
for k, n in cont_data.most_common():
    print("  %3d  %s" % (n, k[:88]))

print()
print("=" * 78)
print("VALOR NAO-OK QUE BATE COM A GUIA (%d)" % len(coin))
print("=" * 78)
for remessa, ev, v, g in coin:
    print("  %-18s %10.2f  <- %s" % (remessa, v, ev[:56]))
