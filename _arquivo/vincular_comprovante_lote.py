"""Vincula o comprovante de cada lote pelo valor declarado.

Roda depois de gravar_lotes.py. Para cada lote sem comprovante, procura um
PDF nas pastas das suas remessas cujo valor extraido seja igual ao total
declarado. Deduplica por hash e limita por tamanho, porque OCR em 800 PDFs
leva minutos.

USO
    python vincular_comprovante_lote.py            # mostra, nao grava
    python vincular_comprovante_lote.py --aplicar
"""
import argparse
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

TOLERANCIA = 0.02
LIMITE_KB = 250     # o comprovante BB tem 6 KB; acima disso raramente e ele


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    with db.cursor() as cur:
        cur.execute("SELECT * FROM lotes")
        lotes = [dict(r) for r in cur.fetchall()]

    print("lotes:", len(lotes))
    vistos = {}
    for lote in lotes:
        if lote.get("comprovante_caminho"):
            print("  lote %s ja vinculado: %s"
                  % (lote["id"], Path(lote["comprovante_caminho"]).name))
            continue
        with db.cursor() as cur:
            cur.execute(
                "SELECT numero_remessa FROM lote_remessas WHERE lote_id = ?",
                (lote["id"],))
            remessas = [r["numero_remessa"] for r in cur.fetchall()]

        total = lote.get("valor_declarado") or 0
        print("\n  lote %s  R$ %.2f  (%d remessas)"
              % (lote["id"], total, len(remessas)))

        achado = None
        hashes = set()
        for rem in remessas:
            pasta = Path(PASTA_ANEXOS_PADRAO) / rem
            if not pasta.is_dir():
                continue
            for f in sorted(pasta.iterdir()):
                if not f.is_file() or f.suffix.lower() != ".pdf":
                    continue
                if f.stat().st_size > LIMITE_KB * 1024:
                    continue
                try:
                    h = hashlib.sha256(f.read_bytes()).hexdigest()
                except OSError:
                    continue
                if h in hashes:
                    continue
                hashes.add(h)
                try:
                    d = pdf_reader.extrair_por_tipo(f, TipoDoc.COMP_CLIENTE)
                except Exception:
                    continue
                v = d.get("valor_reembolso")
                if v and abs(float(v) - total) <= TOLERANCIA:
                    achado = (f, v, h)
                    break
            if achado:
                break

        if not achado:
            print("    nenhum PDF com esse valor")
            continue
        arq, v, h = achado
        print("    encontrado: %s/%s  R$ %.2f" % (arq.parent.name, arq.name, v))
        vistos[lote["id"]] = (arq, v)
        if a.aplicar:
            with db.cursor() as cur:
                cur.execute(
                    "UPDATE lotes SET comprovante_valor=?, comprovante_caminho=? "
                    "WHERE id=?", (float(v), str(arq), lote["id"]))
            print("    vinculado")

    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print("\npronto")


if __name__ == "__main__":
    main()
