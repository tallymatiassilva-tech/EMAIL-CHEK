"""Reprocessa remessas e mostra o antes e o depois. v1

Por padrao nao grava nada: mostra o que mudaria.
Com --aplicar, reprocessa de verdade.

USO
    python reprocessar_vinculo.py                       # dry-run, 1 remessa
    python reprocessar_vinculo.py --todas               # dry-run, 8 remessas
    python reprocessar_vinculo.py --aplicar             # grava, 1 remessa
"""
import sys

import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
TODAS = "--todas" in sys.argv

UMA = ["18121605216946"]
OITO = [
    "10087182446053",
    "18121605216946",
    "18156000695572",
    "18193600333593",
    "18198100377662",
    "18236200491051",
    "18249200617464",
    "18252200234120",
]

CAMPOS = (
    "status",
    "valor_guia",
    "valor_pago_jadlog",
    "valor_reembolso_cliente",
    "caminho_comp_jadlog",
)


def brl(v):
    try:
        return ("%.2f" % float(v)).replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def resumo(r):
    if not r:
        return "(nada)"
    nome = ""
    if r.get("caminho_comp_jadlog"):
        from pathlib import Path
        nome = Path(r["caminho_comp_jadlog"]).name
    return "%-22s guia %10s  pago %10s  %s" % (
        str(r.get("status"))[:22],
        brl(r.get("valor_guia")),
        brl(r.get("valor_pago_jadlog")),
        nome or "(sem comprovante)",
    )


def main():
    alvos = OITO if TODAS else UMA
    print("remessas: %d   modo: %s"
          % (len(alvos), "APLICAR" if APLICAR else "DRY-RUN"))
    print("=" * 78)

    from pipeline import processar_remessa
    from pathlib import Path

    for rem in alvos:
        antes = db.buscar_por_remessa(rem)
        if not antes:
            print()
            print("  %s  NAO ENCONTRADA no banco" % rem)
            continue
        print()
        print("  %s" % rem)
        print("     ANTES  %s" % resumo(antes))

        if not antes.get("caminho_guia"):
            print("     sem caminho_guia: nao da para reprocessar")
            continue
        pasta = Path(antes["caminho_guia"]).parent
        if not pasta.is_dir():
            print("     pasta nao encontrada: %s" % pasta)
            continue

        if not APLICAR:
            print("     (dry-run) vai reprocessar a pasta %s" % pasta.name)
            continue

        try:
            r = processar_remessa(pasta, rem)
        except Exception as e:
            print("     ERRO: %s: %s" % (type(e).__name__, e))
            continue

        depois = db.buscar_por_remessa(rem)
        print("     DEPOIS %s" % resumo(depois))
        if not r.get("ok"):
            print("     ok=False: %s" % r.get("motivo"))

    print()
    print("=" * 78)
    if not APLICAR:
        print("nada gravado. use --aplicar para reprocessar.")
    else:
        print("reprocessado. confira as linhas DEPOIS acima.")


if __name__ == "__main__":
    main()
