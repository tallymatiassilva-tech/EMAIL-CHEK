"""Resume limpeza_geral.csv para revisao antes do --aplicar.

USO
    python revisar_limpeza.py
"""

import csv
from collections import Counter, defaultdict
from pathlib import Path

CSV = Path("limpeza_geral.csv")
ALERTAS = ("layout nao reconhecido", "duplicata preservada", "abortado", "pdf sem tipo")


def ler():
    if not CSV.is_file():
        raise SystemExit("CSV ausente: rode limpar_tudo.py primeiro")
    with CSV.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def grupo(motivo):
    m = motivo.lower()
    if m.startswith("duplicata de"):
        return "duplicata identica"
    if m.startswith("mesmo doc de"):
        return "mesmo documento"
    if "nao e pdf nem planilha" in m:
        return "nao e documento"
    if "planilha preservada" in m:
        return "planilha (fica)"
    if "apontado pelo banco" in m:
        return "apontado pelo banco (fica)"
    if "layout nao reconhecido" in m:
        return "layout nao reconhecido (fica)"
    if "abortado" in m:
        return "abortado (fica)"
    return motivo


def main():
    linhas = ler()
    if not linhas:
        print("CSV vazio: nada a fazer no lote")
        return

    sair = [l for l in linhas if l["acao"] == "quarentena"]
    ficar = [l for l in linhas if l["acao"] != "quarentena"]

    print("=" * 72)
    print("TOTAIS")
    print("=" * 72)
    print("  linhas no CSV     : %d" % len(linhas))
    print("  pastas afetadas   : %d" % len({l["pasta"] for l in linhas}))
    print("  arquivos a mover  : %d" % len(sair))
    print("  arquivos que ficam: %d" % len(ficar))

    print()
    print("=" * 72)
    print("POR MOTIVO")
    print("=" * 72)
    for k, v in Counter(grupo(l["motivo"]) for l in linhas).most_common():
        print("  %-34s %d" % (k, v))

    print()
    print("=" * 72)
    print("O QUE SAIRIA")
    print("=" * 72)
    por_pasta = defaultdict(list)
    for l in sair:
        por_pasta[l["pasta"]].append(l)
    for p in sorted(por_pasta):
        print("  %s  (%d)" % (p, len(por_pasta[p])))
        for l in sorted(por_pasta[p], key=lambda x: x["arquivo"]):
            print(
                "     SAI  %-40s %-20s %8s  %s"
                % (l["arquivo"][:40], l["tipo"][:20], l["valor"], l["motivo"][:44])
            )

    print()
    print("=" * 72)
    print("ALERTAS PARA CONFERIR")
    print("=" * 72)
    achou = False
    for l in linhas:
        m = l["motivo"].lower()
        if any(a in m for a in ALERTAS):
            achou = True
            print("  %-14s %s" % (l["acao"], l["pasta"]))
            print("     %-40s %s" % (l["arquivo"][:40], l["motivo"]))
    if not achou:
        print("  nenhum")

    print()
    print("=" * 72)
    print("COMPROVANTE AGRUPADO (jadlog*)")
    print("=" * 72)
    jad = [l for l in linhas if l["arquivo"].lower().startswith("jadlog")]
    if not jad:
        print("  nenhum no CSV (nao apareceu com sobra em nenhuma pasta)")
    for l in jad:
        print("  %-14s %s  %s  %s" % (l["acao"], l["pasta"], l["valor"], l["motivo"]))

    print()
    print("=" * 72)
    print("VEREDITO")
    print("=" * 72)
    if not sair:
        print("  nada a mover")
        return
    tipos = Counter(grupo(l["motivo"]) for l in sair)
    perigosos = sum(
        v for k, v in tipos.items() if k in ("layout nao reconhecido (fica)",)
    )
    print("  moveria %d arquivo(s) em %d pasta(s)" % (len(sair), len(por_pasta)))
    if perigosos:
        print("  ATENCAO: %d caso(s) de layout nao reconhecido" % perigosos)
    if all(
        grupo(l["motivo"]) in ("duplicata identica", "mesmo documento") for l in sair
    ):
        print("  todos os motivos sao duplicata: seguro para --aplicar")
    else:
        print("  ha motivos alem de duplicata: revise a secao O QUE SAIRIA")


if __name__ == "__main__":
    main()
