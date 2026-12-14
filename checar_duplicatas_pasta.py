"""Mede se houve re-copia de arquivos nas pastas. Leitura apenas.

O QUE RESPONDE
    Arquivo com sufixo _1, _2 existe em pasta de remessa. Isso pode ser
    (a) re-copia do importador resolvendo colisao de nome, ou
    (b) duas copias que ja vieram duplicadas da origem.
    A diferenca esta no md5 e no mtime:
      identico md5 + mtime diferente  -> re-copia em momento diferente
      identico md5 + mtime igual      -> copiado de uma vez so
      md5 diferente                   -> sao arquivos distintos

USO
    python checar_duplicatas_pasta.py
    python checar_duplicatas_pasta.py --csv
"""
import csv
import hashlib
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

GRAVAR = "--csv" in sys.argv
SUFIXO = re.compile(r"^(.*?)(?:_(\d+))?$")


def md5(p, limite=4 * 1024 * 1024):
    try:
        if p.stat().st_size > limite:
            return "grande"
        h = hashlib.md5()
        with p.open("rb") as f:
            for bloco in iter(lambda: f.read(65536), b""):
                h.update(bloco)
        return h.hexdigest()
    except Exception:
        return "erro"


with db.cursor() as c:
    c.execute("SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
              "caminho_comp_cliente FROM reembolsos")
    regs = [dict(r) for r in c.fetchall()]

pastas = {}
for r in regs:
    for col in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        v = (r.get(col) or "").strip()
        if v:
            p = Path(v).parent
            if p.is_dir():
                pastas.setdefault(str(p).lower(), p)
                break

print("=" * 78)
print("DUPLICATAS POR PASTA")
print("=" * 78)
print("  pastas mapeadas pelo banco : %d" % len(pastas))

total_grupos = 0
total_arquivos = 0
resumo = Counter()
linhas = []

for chave, pasta in pastas.items():
    arquivos = [x for x in pasta.iterdir()
                if x.is_file() and not x.name.startswith(".")]
    grupos = defaultdict(list)
    for x in arquivos:
        m = SUFIXO.match(x.stem)
        base = m.group(1).lower() if m else x.stem.lower()
        base = re.sub(r"_(\d+)$", "", base)
        grupos[(base, x.suffix.lower())].append(x)

    for (base, ext), itens in grupos.items():
        if len(itens) < 2:
            continue
        total_grupos += 1
        total_arquivos += len(itens)
        hashes = {x.name: md5(x) for x in itens}
        unicos = set(hashes.values())
        mtimes = sorted(x.stat().st_mtime for x in itens)
        gap = int(mtimes[-1] - mtimes[0])

        if len(unicos) == 1 and "erro" not in unicos:
            tipo = "IDENTICOS mtime igual" if gap < 2 else "IDENTICOS mtime diferente"
        else:
            tipo = "CONTEUDO DIFERENTE"
        resumo[tipo] += 1

        linhas.append({
            "remessa": pasta.name,
            "base": base + ext,
            "n": len(itens),
            "tipo": tipo,
            "gap_horas": round(gap / 3600, 1),
            "arquivos": ", ".join(sorted(x.name for x in itens))[:90],
            "md5": " | ".join(sorted(set(hashes.values())))[:40],
        })

print("  grupos com mais de 1 arquivo homonimo : %d" % total_grupos)
print("  arquivos envolvidos                  : %d" % total_arquivos)
print()
print("  classificacao:")
for k, v in resumo.most_common():
    print("    %-30s %4d" % (k, v))

lidos = [l for l in linhas if l["gap_horas"] > 1]
print()
print("  grupo(s) com mtime separado por mais de 1 hora : %d" % len(lidos))
if lidos:
    print("     -> sinal de copia em momento DIFERENTE, ou seja, re-copia.")
    for l in lidos[:10]:
        print("     %-16s %-40s gap %.1f h" % (l["remessa"], l["base"][:40], l["gap_horas"]))
else:
    print("     -> nenhum. As copias parecem ter sido feitas de uma vez so.")

print()
print("  amostra:")
for l in linhas[:12]:
    print("  %-16s %-38s %dx %-26s %sh"
          % (l["remessa"], l["base"][:38], l["n"], l["tipo"][:26], l["gap_horas"]))

if GRAVAR and linhas:
    destino = Path("_duplicatas_pastas.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    print()
    print("  csv: %s" % destino.resolve())

print()
print("fim. nada foi alterado.")
