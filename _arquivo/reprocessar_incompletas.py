"""Reprocessa as remessas INCOMPLETA que ja tem comprovante do cliente.

Uso:
    python reprocessar_incompletas.py
    python reprocessar_incompletas.py --limite 5
"""
import argparse
from pathlib import Path

import database as db
import pipeline
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png", "comprovante_cliente_*.pdf",
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limite", type=int, default=0)
    a = ap.parse_args()

    alvos = []
    for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg or reg.get("status") != "INCOMPLETA":
            continue
        if not any(next(pasta.glob(p), None) for p in PADROES):
            continue
        alvos.append(pasta)

    if a.limite:
        alvos = alvos[: a.limite]
    print("remessas INCOMPLETA com comprovante:", len(alvos))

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
