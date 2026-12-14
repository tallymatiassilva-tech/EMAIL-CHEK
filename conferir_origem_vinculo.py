"""Confere se o banco aponta para copia e onde ha candidato ambiguo.

Leitura apenas. Recalcula tudo, nao depende de CSV anterior.

CORRIGE O DEFEITO DA MEDICAO ANTERIOR
    O script antigo limitava o md5 a 4 MB e devolvia a string "grande"
    acima disso, o que rotulava dois arquivos grandes e DIFERENTES como
    IDENTICOS. Este hasheia o arquivo inteiro, em streaming.

RESPONDE
    1. quantos arquivos existem nas pastas e quantos estao em duplicata
    2. dos grupos com conteudo diferente, quais tem o banco apontando
       para uma copia _N em vez do original
    3. em quais pastas ha mais de um candidato do mesmo tipo, caso em
       que _primeiro() escolhe por ordem alfabetica
"""
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

SUFIXO = re.compile(r"^(.*?)_(\d+)$")


def md5_int(p):
    h = hashlib.md5()
    try:
        with p.open("rb") as f:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
        return h.hexdigest()
    except Exception as e:
        return "ERRO:%s" % type(e).__name__


with db.cursor() as c:
    c.execute("SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
              "caminho_comp_cliente FROM reembolsos")
    regs = [dict(r) for r in c.fetchall()]

pastas = {}
bancos = defaultdict(list)
for r in regs:
    rem = r["numero_remessa"]
    for col in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        v = (r.get(col) or "").strip()
        if not v:
            continue
        p = Path(v)
        bancos[rem].append(p)
        if p.parent.is_dir():
            pastas.setdefault(str(p.parent).lower(), p.parent)

print("=" * 78)
print("1. VOLUME")
print("=" * 78)

total_arq = 0
em_dup = 0
grupos_diff = []
aponta_copia = []
mult_cand = []

for chave, pasta in pastas.items():
    arquivos = [x for x in pasta.iterdir()
                if x.is_file() and not x.name.startswith(".")]
    if not arquivos:
        continue
    total_arq += len(arquivos)

    # agrupa por base (sem sufixo _N) + extensao
    grupos = defaultdict(list)
    for x in arquivos:
        m = SUFIXO.match(x.stem)
        base = (m.group(1) if m else x.stem).lower()
        grupos[(base, x.suffix.lower())].append(x)

    dup = [g for g in grupos.values() if len(g) > 1]
    em_dup += sum(len(g) for g in dup)

    for g in dup:
        hashes = {x: md5_int(x) for x in g}
        if len(set(hashes.values())) > 1:
            grupos_diff.append((pasta, sorted(g), hashes))

    # quantos documentos distintos de mesmo tipo a pasta oferece
    if len(dup) >= 2:
        mult_cand.append(pasta)

print("  pastas varridas            : %d" % len(pastas))
print("  arquivos nas pastas        : %d" % total_arq)
print("  arquivos em grupo duplicado: %d (%.1f%%)"
      % (em_dup, 100.0 * em_dup / total_arq if total_arq else 0))
print("  grupos com conteudo DIFERENTE : %d" % len(grupos_diff))

print()
print("=" * 78)
print("2. O BANCO APONTA PARA O ORIGINAL OU PARA A COPIA?")
print("=" * 78)

for pasta, itens, hashes in grupos_diff:
    rem = pasta.name
    referenciados = [p for p in bancos.get(rem, []) if p.parent == pasta]
    if not referenciados:
        continue
    ref = referenciados[0]
    m = SUFIXO.match(ref.stem)
    eh_copia = bool(m)
    if eh_copia:
        aponta_copia.append((rem, ref.name, [x.name for x in itens]))
    print("  %-16s banco -> %-38s %s"
          % (rem, ref.name[:38], "COPIA" if eh_copia else "original"))
    for x in itens:
        marca = "<- banco" if x.name == ref.name else ""
        print("      %-44s %s %s" % (x.name[:44], hashes[x][:10], marca))

print()
print("=" * 78)
print("3. LEITURA")
print("=" * 78)
print("  pastas com o banco apontando para copia _N : %d" % len(aponta_copia))
for rem, nome, outros in aponta_copia[:15]:
    print("    %-16s %-38s (candidatos: %s)"
          % (rem, nome[:38], ", ".join(o[:26] for o in outros[:3])))

print()
print("  pastas com mais de um grupo duplicado      : %d" % len(mult_cand))
print()
print("  Se o banco aponta para copia, o vinculo foi feito numa passada")
print("  em que o original nao estava la, ou o importador regravou.")
print("  Sem o codigo do importador nao da para separar os dois casos.")
print()
print("fim. nada foi alterado.")
