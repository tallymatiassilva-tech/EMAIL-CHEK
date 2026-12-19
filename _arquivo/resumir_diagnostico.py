"""Resume o CSV do diagnosticar_anexos_v2.py, sem tocar no Outlook.

Uso:
    python resumir_diagnostico.py
    python resumir_diagnostico.py _diagnostico_anexos.csv
"""
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

ARQ = Path(sys.argv[1] if len(sys.argv) > 1 else "_diagnostico_anexos.csv")
if not ARQ.is_file():
    raise SystemExit("nao achei " + str(ARQ))

FAIXAS = ["<5KB", "5-15KB", "15-50KB", "50-200KB", ">200KB", "-"]

linhas = []
with ARQ.open(encoding="utf-8-sig") as fh:
    for r in csv.DictReader(fh, delimiter=";"):
        try:
            r["bytes"] = int(r.get("bytes") or 0)
        except (TypeError, ValueError):
            r["bytes"] = 0
        linhas.append(r)

if not linhas:
    raise SystemExit("CSV vazio")

print("anexos analisados:", len(linhas))
remessas = {l["remessa"] for l in linhas if l.get("remessa")}
print("remessas na amostra:", len(remessas))

print()
print("=" * 66)
print("TIPO x FAIXA DE TAMANHO (ocorrencias)")
print("=" * 66)
cruz = defaultdict(Counter)
for l in linhas:
    cruz[l.get("faixa") or "-"][l.get("tipo") or "?"] += 1

for f in FAIXAS:
    tipos = cruz.get(f)
    if not tipos:
        continue
    total = sum(tipos.values())
    print()
    print("  %-10s %d anexo(s)" % (f, total))
    for t, n in tipos.most_common():
        print("      %-32s %d" % (t, n))

print()
print("=" * 66)
print("TOTAL POR TIPO")
print("=" * 66)
por_tipo = Counter(l.get("tipo") or "?" for l in linhas)
for t, n in por_tipo.most_common():
    print("  %-36s %d" % (t, n))

achados = [l for l in linhas if l.get("tipo") == "COMPROVANTE_REEMBOLSO"]
print()
print("=" * 66)
print("COMPROVANTES DO CLIENTE ENCONTRADOS:", len(achados))
print("=" * 66)
for l in achados:
    print("  %s | %-34s %8d B %s"
          % (l["remessa"], (l.get("arquivo") or "")[:34], l["bytes"], l.get("faixa")))

desc = [l for l in linhas if l.get("tipo") == "DOCUMENTO_DESCONHECIDO"]
print()
print("=" * 66)
print("DESCONHECIDOS:", len(desc))
print("=" * 66)
por_ext = Counter((l.get("ext") or "?") for l in desc)
for e, n in por_ext.most_common():
    print("  %-12s %d" % (e, n))

print()
print("  os 15 desconhecidos de menor tamanho, candidatos a comprovante:")
for l in sorted(desc, key=lambda x: x["bytes"])[:15]:
    print("    %-38s %8d B  %s" % ((l.get("arquivo") or "")[:38], l["bytes"], l.get("remessa")))

erros = [l for l in linhas if "ERRO" in (l.get("tipo") or "")]
print()
print("erros de leitura/salvamento:", len(erros))
for l in erros[:10]:
    print("  ", l.get("remessa"), l.get("arquivo"), l.get("tipo"))

print()
print("=" * 66)
print("REMESSAS COM E-MAIL MAS SEM NADA RECONHECIDO")
print("=" * 66)
por_remessa = defaultdict(list)
for l in linhas:
    por_remessa[l.get("remessa")].append(l.get("tipo"))
sem_nada = [r for r, ts in por_remessa.items()
            if ts and "COMPROVANTE_REEMBOLSO" not in ts]
print("  %d de %d remessas da amostra" % (len(sem_nada), len(por_remessa)))
