"""Confere e reprocessa os comprovantes vinculados pelo lote.

Uso:
    python fechar_vinculos.py --conferir
    python fechar_vinculos.py --reprocessar
    python fechar_vinculos.py --reprocessar --limite 10

--conferir     lista os vinculados, com hash, e aponta o mesmo
               arquivo repetido em remessas diferentes
--reprocessar  roda o pipeline so nas remessas que tem arquivo
               comprovante_cliente_* na pasta e ainda nao tem
               caminho_comp_cliente no banco
"""
import argparse
import csv
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

ARQ = Path("_vinculo_lote.csv")
PADROES = (
    "comprovante_cliente_*.jpg",
    "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png",
    "comprovante_cliente_*.pdf",
)


def conferir():
    if not ARQ.is_file():
        raise SystemExit("nao achei _vinculo_lote.csv")

    por_hash = defaultdict(list)
    total = 0
    with ARQ.open(encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh, delimiter=";"):
            if r.get("resultado") != "vinculado":
                continue
            alvo = Path(PASTA_ANEXOS_PADRAO) / r["remessa"] / (r.get("arquivo") or "")
            if not alvo.is_file():
                print("  SUMIU:", r["remessa"], r.get("arquivo"))
                continue
            h = hashlib.sha256(alvo.read_bytes()).hexdigest()
            por_hash[h].append((r["remessa"], alvo.name, alvo.stat().st_size))
            total += 1

    print("arquivos vinculados:", total)
    print("hashes distintos  :", len(por_hash))
    print()

    repetidos = {h: v for h, v in por_hash.items() if len(v) > 1}
    if not repetidos:
        print("nenhum arquivo repetido entre remessas.")
        return

    print("=" * 74)
    print("MESMO ARQUIVO EM MAIS DE UMA REMESSA:", len(repetidos), "caso(s)")
    print("=" * 74)
    for h, itens in repetidos.items():
        print()
        print("  hash", h[:12], "|", len(itens), "remessas |", itens[0][2], "bytes")
        for rem, nome, _ in itens:
            print("     ", rem, "|", nome)
    print()
    print("  Pagamento agrupado legitimo ou falso positivo: confira antes.")


def reprocessar(limite):
    import pipeline

    raiz = Path(PASTA_ANEXOS_PADRAO)
    alvos = []
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg or reg.get("caminho_comp_cliente"):
            continue
        if not any(next(pasta.glob(p), None) for p in PADROES):
            continue
        alvos.append(pasta)

    if limite:
        alvos = alvos[:limite]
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
    print()
    print("confira o status depois:")
    print('  python -c "import collections,database as db;from pathlib import Path;from config import PASTA_ANEXOS_PADRAO;c=collections.Counter()'
          ';[c.update([db.buscar_por_remessa(p.name).get(chr(39)+chr(39)) if 0 else db.buscar_por_remessa(p.name).get(\'status\')])'
          ' for p in Path(PASTA_ANEXOS_PADRAO).iterdir() if p.is_dir() and db.buscar_por_remessa(p.name)];print(c)"')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conferir", action="store_true")
    ap.add_argument("--reprocessar", action="store_true")
    ap.add_argument("--limite", type=int, default=0)
    a = ap.parse_args()

    if a.conferir:
        conferir()
    if a.reprocessar:
        reprocessar(a.limite)
    if not (a.conferir or a.reprocessar):
        print("uso: python fechar_vinculos.py --conferir | --reprocessar")


if __name__ == "__main__":
    main()
