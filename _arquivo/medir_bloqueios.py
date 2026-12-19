"""Separa valor ausente de valor em baixa confianca nas INCOMPLETA.

A regra de obrigatoriedade do comprovante do cliente e
('valor_reembolso', 'data_reembolso') — CNPJ nao esta la. Este script
mostra, para cada campo obrigatorio que falha, se o estado e NAO_LIDO
(ilegivel de fato) ou BAIXA (lido, com confianca menor), e se o valor
lido coincide com a guia.

Somente leitura.
"""
import collections
import json
from pathlib import Path

import database as db
from config import CAMPOS_OBRIGATORIOS, PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png", "comprovante_cliente_*.pdf",
)
TOL = 0.02
OBRIG = tuple(CAMPOS_OBRIGATORIOS.get("COMPROVANTE_REEMBOLSO", ()))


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


def nivel(e):
    t = str(e or "").lower()
    if not t:
        return "ausente"
    if t.startswith("ok"):
        return "ok"
    if "baixa" in t:
        return "baixa"
    return "nao_lido"


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


print("obrigatorios do comprovante do cliente:", OBRIG)
print()

combinacoes = collections.Counter()
baixa_com_valor_certo = []
nao_lido_valor = []
sem_campo_obrigatorio = []

for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not pasta.is_dir():
        continue
    reg = db.buscar_por_remessa(pasta.name)
    if not reg or reg.get("status") != "INCOMPLETA":
        continue
    if not reg.get("caminho_comp_cliente"):
        continue

    campos = estados_de(reg, Path(str(reg["caminho_comp_cliente"])).name)
    if not campos:
        arq = achar(pasta)
        campos = estados_de(reg, arq.name) if arq else {}

    nv = {c: nivel(campos.get(c)) for c in OBRIG}
    combinacoes[tuple(sorted(nv.values()))] += 1

    valor_ok = nv.get("valor_reembolso") == "ok" and \
        nv.get("data_reembolso") == "ok"

    if valor_ok:
        sem_campo_obrigatorio.append(pasta.name)
        continue

    v = num(reg.get("valor_reembolso_cliente"))
    g = num(reg.get("valor_guia")) or num(reg.get("valor_pago_jadlog"))
    bate = v is not None and g is not None and abs(v - g) <= TOL

    if nv.get("valor_reembolso") == "nao_lido":
        nao_lido_valor.append((pasta.name, reg, v, g))
    elif nv.get("valor_reembolso") == "baixa" and bate:
        baixa_com_valor_certo.append((pasta.name, reg, v, g))

print("=" * 78)
print("1. ESTADO DOS CAMPOS OBRIGATORIOS")
print("=" * 78)
for combo, n in combinacoes.most_common():
    print("  %-34s %3d" % (" + ".join(combo), n))

print()
print("=" * 78)
print("2. VALOR EM BAIXA CONFIANCA MAS IGUAL A GUIA")
print("=" * 78)
print("  total:", len(baixa_com_valor_certo))
print()
for remessa, reg, v, g in baixa_com_valor_certo[:25]:
    print("  %-18s banco %9s | guia %9s | dif %.2f"
          % (remessa, v, g, abs((v or 0) - (g or 0))))
if len(baixa_com_valor_certo) > 25:
    print("  ... e mais", len(baixa_com_valor_certo) - 25)

print()
print("=" * 78)
print("3. VALOR REALMENTE NAO LIDO")
print("=" * 78)
print("  total:", len(nao_lido_valor))
print()
for remessa, reg, v, g in nao_lido_valor[:25]:
    print("  %-18s banco %9s | guia %9s" % (remessa, v, g))
if len(nao_lido_valor) > 25:
    print("  ... e mais", len(nao_lido_valor) - 25)

print()
print("=" * 78)
print("4. SEM NENHUM OBRIGATORIO FALHANDO (trava em outra regra)")
print("=" * 78)
print("  total:", len(sem_campo_obrigatorio))
for n in sem_campo_obrigatorio:
    print("   ", n)
