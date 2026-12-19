"""Checagem dos tres pontos duvidosos do aging. Leitura apenas.

1. O patch da fatura esta no arquivo?
2. Quais extensoes estao realmente vinculadas nas 25?
3. data_importacao e distribuida ou foi sobrescrita em massa?
"""
import importlib
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

IMG = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
PDF = {".pdf"}

# ---------------------------------------------------------------- 1. patch
print("=" * 78)
print("1. PATCH DA FATURA")
print("=" * 78)
alvo = Path("document_classifier.py")
if alvo.is_file():
    txt = alvo.read_text(encoding="utf-8-sig", errors="ignore")
    tem = "# === PATCH FATURA (adapta) ===" in txt
    print("  arquivo : %s (%.1f KB)" % (alvo, alvo.stat().st_size / 1024))
    print("  patch   : %s" % ("APLICADO" if tem else "NAO APLICADO"))
else:
    print("  document_classifier.py nao encontrado")

mod = importlib.import_module("document_classifier")
fn = mod.classificar

with db.cursor() as c:
    c.execute("SELECT numero_remessa, caminho_comp_cliente FROM reembolsos "
              "WHERE numero_remessa IN (?,?)",
              ("18226901055723", "18226901149915"))
    for row in c.fetchall():
        d = dict(row)
        p = Path(d["caminho_comp_cliente"] or "")
        if p.is_file():
            r = fn(p)
            tipo = str(r[0] if isinstance(r, tuple) else r)
            marca = "OK" if "DESCONHECID" in tipo.upper() else "AINDA COMPROVANTE"
            print("  %s -> %-26s %s" % (d["numero_remessa"], tipo[:26], marca))
        else:
            print("  %s -> caminho nao existe no disco" % d["numero_remessa"])

# ---------------------------------------------------------------- 2. extensoes
print()
print("=" * 78)
print("2. O QUE ESTA REALMENTE VINCULADO NAS 25")
print("=" * 78)

with db.cursor() as c:
    c.execute("SELECT numero_remessa, status, data_importacao, caminho_guia, "
              "caminho_comp_jadlog, caminho_comp_cliente FROM reembolsos "
              "WHERE status IN ('INCOMPLETA','AGUARDANDO_REEMBOLSO')")
    todas = [dict(r) for r in c.fetchall()]

situacao = Counter()
exts = Counter()
sem_doc = []

for r in todas:
    caminhos = [(c, (r.get(c) or "").strip())
                for c in ("caminho_guia", "caminho_comp_jadlog",
                          "caminho_comp_cliente")]
    existem = [(c, Path(x)) for c, x in caminhos if x and Path(x).is_file()]
    if not existem:
        situacao["NENHUM ARQUIVO VINCULADO EXISTE"] += 1
        sem_doc.append(r)
        continue
    for _, p in existem:
        exts[p.suffix.lower()] += 1
    if all(p.suffix.lower() in IMG for _, p in existem):
        situacao["SO IMAGEM VINCULADA (existe)"] += 1
    elif any(p.suffix.lower() in PDF for _, p in existem):
        situacao["TEM PDF VINCULADO (existe)"] += 1
    else:
        situacao["OUTRO FORMATO"] += 1

for k, v in situacao.most_common():
    print("  %-40s %4d" % (k, v))
print()
print("  extensoes dos arquivos vinculados que existem:")
for k, v in exts.most_common(8):
    print("    %-8s %4d" % (k or "(sem ext)", v))

print()
print("  remessas sem NENHUM arquivo vinculado existente: %d" % len(sem_doc))
for r in sem_doc[:12]:
    print("    %-16s %-22s import %s"
          % (r["numero_remessa"], r["status"],
             (r.get("data_importacao") or "-")[:10]))

# ---------------------------------------------------------------- 3. data
print()
print("=" * 78)
print("3. data_importacao EM TODAS AS 989")
print("=" * 78)
with db.cursor() as c:
    c.execute("SELECT COUNT(*) AS n FROM reembolsos")
    total = dict(c.fetchone())["n"]
    c.execute("SELECT substr(data_importacao,1,10) AS d, COUNT(*) AS n "
              "FROM reembolsos GROUP BY d ORDER BY n DESC LIMIT 10")
    linhas = [dict(r) for r in c.fetchall()]

for l in linhas:
    pct = 100.0 * l["n"] / total if total else 0
    print("  %-12s %4d  %5.1f%%" % (l["d"] or "(vazia)", l["n"], pct))

print()
if linhas and linhas[0]["n"] == total:
    print("  TODAS as remessas tem a mesma data: a coluna foi sobrescrita")
    print("  em massa e o aging nao mede tempo de espera. Descarte os dias.")
elif linhas and linhas[0]["n"] > total * 0.5:
    print("  Mais da metade na mesma data. Investigue antes de confiar nos dias.")
else:
    print("  A data varia entre remessas. O campo parece refletir entrada real.")

print()
print("fim. nada foi alterado.")
