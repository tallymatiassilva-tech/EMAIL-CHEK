import sys
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from collections import defaultdict
import hashlib, shutil

import database as db
from config import Status, PASTA_ANEXOS_PADRAO

raiz = Path(PASTA_ANEXOS_PADRAO)
q = raiz / "_duplicados_quarentena"

print("1) EFEITO EM 8 REMESSAS")
with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, caminho_guia FROM reembolsos "
        "WHERE status = ? ORDER BY numero_remessa LIMIT 8",
        (Status.AGUARDANDO,),
    )
    amostra = [dict(r) for r in cur.fetchall()]

for l in amostra:
    if not l["caminho_guia"]:
        continue
    pasta = Path(l["caminho_guia"]).parent
    if not pasta.is_dir():
        continue
    grupos = defaultdict(list)
    for a in sorted(pasta.iterdir()):
        if not a.is_file():
            continue
        try:
            chave = (a.stat().st_size, hashlib.sha256(a.read_bytes()).hexdigest())
        except OSError:
            continue
        grupos[chave].append(a.name)
    antes = sum(len(v) for v in grupos.values())
    print("  " + l["numero_remessa"] + ": " + str(antes) + " arquivos -> " + str(len(grupos)) + " depois")

refs = set()
with db.cursor() as cur:
    cur.execute("PRAGMA table_info(reembolsos)")
    cols = [r["name"] for r in cur.fetchall() if r["name"].startswith("caminho_")]
    for c in cols:
        cur.execute("SELECT " + c + " AS v FROM reembolsos WHERE " + c + " IS NOT NULL")
        for r in cur.fetchall():
            try:
                refs.add(Path(r["v"]).resolve())
            except Exception:
                pass

print()
print("2) ARQUIVOS _1 NO DISCO")
soltos = [a for a in raiz.rglob("*_1.*") if a.is_file() and "_duplicados_quarentena" not in a.parts]
iguais, diferentes, protegidos = [], [], []
for a in soltos:
    base = a.with_name(a.stem[:-2] + a.suffix)
    if a.resolve() in refs:
        protegidos.append(a)
        continue
    if base.is_file():
        try:
            if base.read_bytes() == a.read_bytes():
                iguais.append(a)
            else:
                diferentes.append(a)
        except OSError:
            diferentes.append(a)
    else:
        diferentes.append(a)

print("  encontrados:     " + str(len(soltos)))
print("  copias exatas:   " + str(len(iguais)))
print("  conteudo distinto: " + str(len(diferentes)))
print("  usados no banco: " + str(len(protegidos)))

movidos = 0
for a in iguais:
    destino = q / a.relative_to(raiz)
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(a), str(destino))
        movidos += 1
    except OSError as e:
        print("  falhou:", a.name, e)

print()
print("3) MOVIDOS PARA QUARENTENA: " + str(movidos))
print("   " + str(q))
print("   nada foi apagado. para voltar, mova de volta.")
