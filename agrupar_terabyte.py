"""Agrupamento da TERABYTE e varredura de comprovante maior que a guia.

LE SOMENTE. Nao altera banco, nao move arquivo.

SECAO 1  procura combinacao de guias que fecha o valor de um comprovante
         Jadlog especifico (padrao 719,77, o da remessa 18121605216946).
SECAO 2  lista todas as remessas em que valor_pago_jadlog > valor_guia.
         Cada uma e um comprovante cobrindo mais de uma guia.

USO
    python agrupar_terabyte.py
    python agrupar_terabyte.py --alvo 719.77
    python agrupar_terabyte.py --filtro TERABYTE --alvo 719.77
"""
import argparse
import sys
from collections import defaultdict

import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

TOL = 0.01


def num(v):
    """Valor numerico ou None. Aceita texto com virgula e rotulo do PDF."""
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
    if v is None:
        return "-"
    return ("%.2f" % v).replace(".", ",")


def carregar():
    with db.cursor() as c:
        c.execute("SELECT numero_remessa FROM lote_remessas")
        em_lote = {str(x["numero_remessa"]) for x in c.fetchall()}
        c.execute(
            "SELECT numero_remessa, tomador, cliente, status, valor_guia, "
            "valor_pago_jadlog, valor_reembolso_cliente "
            "FROM reembolsos ORDER BY numero_remessa"
        )
        regs = [dict(x) for x in c.fetchall()]
    for r in regs:
        r["guia"] = num(r.get("valor_guia"))
        r["pago"] = num(r.get("valor_pago_jadlog"))
        r["reemb"] = num(r.get("valor_reembolso_cliente"))
        r["em_lote"] = str(r["numero_remessa"]) in em_lote
    return regs


def combos(alvo, itens, max_por_soma=3, limite_itens=12):
    """Combinacoes de itens que somam o alvo, dentro da tolerancia."""
    alvo_c = int(round(alvo * 100))
    tol_c = int(round(TOL * 100))
    teto = alvo_c + tol_c
    dp = {0: [()]}
    for idx, valor_c in itens:
        if valor_c <= 0 or valor_c > teto:
            continue
        for soma in sorted(dp.keys(), reverse=True):
            nova = soma + valor_c
            if nova > teto:
                continue
            bucket = dp.setdefault(nova, [])
            if len(bucket) >= max_por_soma:
                continue
            for combo in list(dp[soma]):
                if len(combo) >= limite_itens:
                    continue
                novo = combo + (idx,)
                if novo not in bucket:
                    bucket.append(novo)
    achados = []
    for soma in range(max(0, alvo_c - tol_c), teto + 1):
        for combo in dp.get(soma, []):
            if combo:
                achados.append((soma / 100.0, combo))
    achados.sort(key=lambda x: (len(x[1]), -x[0]))
    return achados


def secao1(regs, filtro, alvo):
    print("=" * 74)
    print("1. COMBINACAO QUE FECHA R$ %s" % brl(alvo))
    if filtro:
        print("   filtro: %s" % filtro)
    print("=" * 74)

    alvo_norm = filtro.upper()
    cand = [
        r for r in regs
        if alvo_norm in ((r.get("tomador") or "") + " "
                         + (r.get("cliente") or "")).upper()
    ]
    if not cand:
        print("  nenhuma remessa com '%s' no tomador ou cliente." % filtro)
        return

    com_valor = [r for r in cand if r["guia"] is not None]
    sem_valor = [r for r in cand if r["guia"] is None]
    total = round(sum(r["guia"] for r in com_valor), 2)

    print("  candidatas        : %d" % len(cand))
    print("  com valor de guia : %d  (soma R$ %s)"
          % (len(com_valor), brl(total)))
    print("  sem valor legivel : %d" % len(sem_valor))
    if sem_valor:
        for r in sem_valor[:10]:
            print("     %s  valor_guia=%r"
                  % (r["numero_remessa"], r.get("valor_guia")))
        if len(sem_valor) > 10:
            print("     ... e %d outras" % (len(sem_valor) - 10))

    print()
    print("  remessas candidatas (valor da guia):")
    for r in sorted(com_valor, key=lambda x: (x["guia"], x["numero_remessa"])):
        marca = " [lote]" if r["em_lote"] else ""
        print("     %-16s %10s  %-22s %s%s"
              % (r["numero_remessa"], brl(r["guia"]),
                 (r.get("status") or "")[:22], (r.get("tomador") or "")[:26],
                 marca))

    itens = list(enumerate([r["guia"] for r in com_valor]))
    achados = combos(alvo, [(i, int(round(v * 100))) for i, v in itens])

    print()
    if not achados:
        print("  NENHUMA combinacao fecha R$ %s." % brl(alvo))
        print("  Isso significa que o comprovante cobre guia que nao esta")
        print("  nesta base, ou o valor foi lido errado.")
        return

    print("  %d combinacao(oes) encontrada(s), menores primeiro:"
          % len(achados))
    for n, (soma, combo) in enumerate(achados, 1):
        print()
        print("  --- combinacao %d: %d item(ns), soma R$ %s ---"
              % (n, len(combo), brl(soma)))
        for i in combo:
            r = com_valor[i]
            print("     %-16s %10s  %s"
                  % (r["numero_remessa"], brl(r["guia"]),
                     (r.get("tomador") or "")[:30]))
        fora = [r for i, r in enumerate(com_valor) if i not in combo]
        if fora:
            print("     nao cobertas nesta hipotese: %d remessa(s), R$ %s"
                  % (len(fora), brl(round(sum(x["guia"] for x in fora), 2))))


def secao2(regs):
    print()
    print("=" * 74)
    print("2. COMPROVANTE JADLOG MAIOR QUE A GUIA")
    print("=" * 74)

    casos = [
        r for r in regs
        if r["guia"] is not None and r["pago"] is not None
        and r["pago"] > r["guia"] + TOL
    ]
    if not casos:
        print("  nenhum caso. Todo comprovante bate com a guia.")
        return

    excesso = round(sum(r["pago"] - r["guia"] for r in casos), 2)
    cobertos = round(sum(r["guia"] for r in casos), 2)
    pagos = round(sum(r["pago"] for r in casos), 2)
    print("  remessas com comprovante maior: %d" % len(casos))
    print("  soma das guias                : R$ %s" % brl(cobertos))
    print("  soma dos comprovantes         : R$ %s" % brl(pagos))
    print("  excesso a agrupar             : R$ %s" % brl(excesso))
    ja = [r for r in casos if r["em_lote"]]
    print("  desses, ja formalizados em lote: %d" % len(ja))

    por_tomador = defaultdict(lambda: [0, 0.0, 0.0])
    for r in casos:
        k = (r.get("tomador") or r.get("cliente") or "-").strip() or "-"
        por_tomador[k][0] += 1
        por_tomador[k][1] += r["guia"]
        por_tomador[k][2] += r["pago"]

    print()
    print("  por tomador (top 15 por excesso):")
    for k, (q, g, p) in sorted(
        por_tomador.items(), key=lambda x: -(x[1][2] - x[1][1])
    )[:15]:
        print("     %-34s %3d  guia %11s  pago %11s  exc %9s"
              % (k[:34], q, brl(round(g, 2)), brl(round(p, 2)),
                 brl(round(p - g, 2))))

    print()
    print("  casos individuais:")
    for r in sorted(casos, key=lambda x: -(x["pago"] - x["guia"]))[:40]:
        print("     %-16s guia %10s  pago %10s  exc %9s  %-20s %s"
              % (r["numero_remessa"], brl(r["guia"]), brl(r["pago"]),
                 brl(round(r["pago"] - r["guia"], 2)),
                 (r.get("status") or "")[:20],
                 (r.get("tomador") or "")[:24]))
    if len(casos) > 40:
        print("     ... e %d outros" % (len(casos) - 40))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alvo", type=float, default=719.77)
    ap.add_argument("--filtro", default="TERABYTE")
    a = ap.parse_args()

    regs = carregar()
    secao1(regs, a.filtro, a.alvo)
    secao2(regs)


if __name__ == "__main__":
    main()
