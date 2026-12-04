"""Reprocessa apenas as remessas que ganharam comprovante do cliente.

Uso:
    python reprocessar_novos.py
    python reprocessar_novos.py --limite 10

Seleciona remessas sem caminho_comp_cliente no banco que ja tem um
arquivo comprovante_cliente_* na pasta, e roda o pipeline so nessas.
"""
import argparse
from pathlib import Path

import database as db
import pipeline
from config import PASTA_ANEXOS_PADRAO

PADROES = ("comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
           "comprovante_cliente_*.png", "comprovante_cliente_*.pdf")


def pendentes():
    raiz = Path(PASTA_ANEXOS_PADRAO)
    if not raiz.is_dir():
        return []
    alvos = []
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        if reg.get("caminho_comp_cliente"):
            continue
        if not any(next(pasta.glob(p), None) for p in PADROES):
            continue
        alvos.append(pasta)
    return alvos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limite", type=int, default=0)
    args = ap.parse_args()

    alvos = pendentes()
    if args.limite:
        alvos = alvos[: args.limite]
    print("remessas com comprovante novo a reprocessar:", len(alvos))

    ok = falhou = 0
    for n, pasta in enumerate(alvos, 1):
        print()
        print("[%d/%d] %s" % (n, len(alvos), pasta.name))
        try:
            r = pipeline.processar_remessa(pasta, pasta.name)
            if r.get("ok"):
                ok += 1
            else:
                falhou += 1
            print("   ", r.get("motivo", "processado"))
        except Exception as e:
            falhou += 1
            print("    ERRO:", e)

    print()
    print("ok:", ok, "| falhas:", falhou)


if __name__ == "__main__":
    main()
