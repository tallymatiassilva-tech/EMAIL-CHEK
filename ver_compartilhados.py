"""Diagnostico de pagamentos agrupados nao formalizados. LE SOMENTE.

USO
    python ver_compartilhados.py
    python ver_compartilhados.py --csv compartilhados.csv
"""
import argparse
import csv
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import config

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def norm(cam):
    if not cam:
        return ""
    return str(cam).replace("/", "\\").strip().lower()


def _f(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0


def brl(v):
    return ("%.2f" % v).replace(".", ",")


def abre():
    c = sqlite3.connect(str(config.DB_PATH))
    c.row_factory = sqlite3.Row
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    a = ap.parse_args()

    with abre() as c:
        rs = [dict(x) for x in c.execute(
            "SELECT numero_remessa, tomador, valor_guia, "
            "caminho_comp_jadlog, status FROM reembolsos "
            "ORDER BY numero_remessa")]
        lr = {str(x["numero_remessa"]): x["lote_id"] for x in c.execute(
            "SELECT numero_remessa, lote_id FROM lote_remessas")}
        ls = [dict(x) for x in c.execute(
            "SELECT id, comprovante_caminho, comprovante_valor, "
            "qtd_remessas FROM lotes ORDER BY id")]

    por_comp = defaultdict(list)
    for r in rs:
        k = norm(r["caminho_comp_jadlog"])
        if k:
            por_comp[k].append(r)

    compartilhados = {k: v for k, v in por_comp.items() if len(v) > 1}

    print("=" * 78)
    print("1. COMPROVANTES JADLOG USADOS POR MAIS DE UMA REMESSA")
    print("=" * 78)
    print("%-42s %3s %10s %6s %6s" % ("arquivo", "n", "soma guia", "lote", "fora"))
    print("-" * 78)

    candidatos = []
    tot_fora = 0
    tot_valor = 0.0
    for k, itens in sorted(compartilhados.items(),
                           key=lambda kv: (-len(kv[1]), kv[0])):
        nome = Path(itens[0]["caminho_comp_jadlog"] or "").name
        dentro = [x for x in itens if str(x["numero_remessa"]) in lr]
        fora = [x for x in itens if str(x["numero_remessa"]) not in lr]
        soma = round(sum(_f(x["valor_guia"]) for x in itens), 2)
        print("%-42s %3d %10s %6d %6d"
              % (nome[:42], len(itens), brl(soma), len(dentro), len(fora)))
        if fora:
            candidatos.append({
                "arquivo": nome,
                "comprovante": itens[0]["caminho_comp_jadlog"],
                "n_total": len(itens),
                "n_fora": len(fora),
                "soma_fora": round(sum(_f(x["valor_guia"]) for x in fora), 2),
                "remessas_fora": ", ".join(
                    str(x["numero_remessa"]) for x in fora),
                "tomadores": "; ".join(sorted({
                    (x["tomador"] or "")[:28] for x in fora})),
            })
            tot_fora += len(fora)
            tot_valor += sum(_f(x["valor_guia"]) for x in fora)

    if not compartilhados:
        print("  nenhum: cada comprovante Jadlog pertence a uma so remessa")
    print("-" * 78)
    print("  comprovantes compartilhados: %d" % len(compartilhados))
    print("  remessas sem lote dentro deles: %d (%s)"
          % (tot_fora, brl(round(tot_valor, 2))))

    print()
    print("=" * 78)
    print("2. CANDIDATOS A LOTE AINDA NAO FORMADO")
    print("=" * 78)
    if not candidatos:
        print("  nenhum. Os agrupamentos que existem ja estao em lote.")
    for x in candidatos:
        print("  %s" % x["arquivo"])
        print("     %d de %d remessas fora de lote, soma %s"
              % (x["n_fora"], x["n_total"], brl(x["soma_fora"])))
        print("     tomador: %s" % (x["tomadores"] or "-"))
        print("     remessas: %s" % x["remessas_fora"])

    invisiveis = [r for r in rs
                  if str(r["numero_remessa"]) not in lr
                  and not norm(r["caminho_comp_jadlog"])]
    print()
    print("=" * 78)
    print("3. SEM LOTE E SEM COMPROVANTE (invisiveis hoje)")
    print("=" * 78)
    print("  total: %d" % len(invisiveis))
    for r in invisiveis:
        print("  %-16s %-34s %10s  %s"
              % (r["numero_remessa"], (r["tomador"] or "-")[:34],
                 brl(_f(r["valor_guia"])), r["status"] or ""))

    print()
    print("=" * 78)
    print("4. COMPROVANTE DE LOTE COM REMESSA FORA DO LOTE")
    print("=" * 78)
    achou = False
    for l in ls:
        k = norm(l["comprovante_caminho"])
        if not k:
            continue
        itens = por_comp.get(k, [])
        fora = [x for x in itens if str(x["numero_remessa"]) not in lr]
        if fora:
            achou = True
            print("  lote %s (%s): %d remessa(s) usa o mesmo comprovante "
                  "mas esta fora do lote" % (l["id"],
                                             Path(l["comprovante_caminho"]).name,
                                             len(fora)))
            for x in fora:
                print("     %s  %s" % (x["numero_remessa"],
                                       (x["tomador"] or "-")[:34]))
    if not achou:
        print("  nada. Nenhum comprovante de lote aparece em remessa solta.")

    if a.csv and candidatos:
        with open(a.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, delimiter=";",
                               fieldnames=list(candidatos[0].keys()))
            w.writeheader()
            w.writerows(candidatos)
        print("\ncsv: %s" % a.csv)


if __name__ == "__main__":
    main()
