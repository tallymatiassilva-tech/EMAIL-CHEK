"""Confere os comprovantes vinculados pelo lote.

Uso:
    python conferir_vinculos.py

Mostra cada remessa vinculada, o arquivo copiado, o tamanho e o hash,
e avisa quando o MESMO arquivo aparece em remessas diferentes.
"""
import csv
import hashlib
from pathlib import Path

from config import PASTA_ANEXOS_PADRAO

ARQ = Path("_vinculo_lote.csv")
if not ARQ.is_file():
    raise SystemExit("nao achei _vinculo_lote.csv. Rode o lote primeiro.")

por_hash = {}
linhas = []

with ARQ.open(encoding="utf-8-sig") as fh:
    for r in csv.DictReader(fh, delimiter=";"):
        if r.get("resultado") != "vinculado":
            continue
        pasta = Path(PASTA_ANEXOS_PADRAO) / r["remessa"]
        alvo = pasta / (r.get("arquivo") or "")
        if not alvo.is_file():
            print("  SUMIU:", r["remessa"], r.get("arquivo"))
            continue
        h = hashlib.sha256(alvo.read_bytes()).hexdigest()
        tam = alvo.stat().st_size
        por_hash.setdefault(h, []).append((r["remessa"], alvo.name, tam))
        linhas.append((r["remessa"], alvo.name, tam, h[:12]))

print("arquivos vinculados:", len(linhas))
print("hashes distintos  :", len(por_hash))
print()
print("%-18s %-38s %9s %-13s" % ("REMESSA", "ARQUIVO", "BYTES", "HASH"))
print("-" * 82)
for rem, nome, tam, hh in linhas:
    print("%-18s %-38s %9d %-13s" % (rem, nome[:38], tam, hh))

repetidos = {h: v for h, v in por_hash.items() if len(v) > 1}
if repetidos:
    print()
    print("=" * 82)
    print("MESMO ARQUIVO EM MAIS DE UMA REMESSA")
    print("=" * 82)
    for h, itens in repetidos.items():
        print()
        print("  hash", h[:12], "|", len(itens), "remessas")
        for rem, nome, tam in itens:
            print("     ", rem, "|", nome, "|", tam, "bytes")
    print()
    print("  Confira se e pagamento agrupado legitimo ou falso positivo.")
