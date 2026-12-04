"""Leitura estatica do _primeiro e escala do problema.

NAO roda OCR, NAO classifica, NAO altera nada.

1. def _primeiro: assinatura e corpo
2. chamadas de _primeiro( e o tipo pedido
3. como o item da lista de documentos guarda o valor extraido
4. escala: quantas remessas tem valor_pago_jadlog diferente da guia
"""
import re
from pathlib import Path

import database as db

IGNORAR = ("_BACKUP_", "_antes_")


def ler(arq):
    try:
        return arq.read_text(encoding="utf-8-sig", errors="ignore").split("\n")
    except OSError:
        return []


print("=" * 74)
print("1. DEF _primeiro")
print("=" * 74)
achou = False
for arq in sorted(Path(".").glob("*.py")):
    if any(x in arq.name for x in IGNORAR):
        continue
    linhas = ler(arq)
    for i, l in enumerate(linhas):
        if not re.match(r"\s*def _primeiro\b", l):
            continue
        achou = True
        print("\n  %s  L%d" % (arq.name, i + 1))
        indent = len(l) - len(l.lstrip())
        for k in range(i, min(i + 30, len(linhas))):
            atual = linhas[k]
            if k > i and atual.strip() and (len(atual) - len(atual.lstrip())) <= indent:
                break
            print("    %s" % atual.rstrip()[:88])
if not achou:
    print("  nenhuma def _primeiro")
    for arq in sorted(Path(".").glob("*.py")):
        if any(x in arq.name for x in IGNORAR):
            continue
        for i, l in enumerate(ler(arq)):
            if re.search(r"def\s+\w*primeiro", l):
                print("  %-16s L%-5d %s" % (arq.name, i + 1, l.strip()[:70]))

print()
print("=" * 74)
print("2. CHAMADAS DE _primeiro(")
print("=" * 74)
for arq in sorted(Path(".").glob("*.py")):
    if any(x in arq.name for x in IGNORAR):
        continue
    for i, l in enumerate(ler(arq)):
        b = l.strip()
        if "_primeiro(" not in b or b.startswith("#"):
            continue
        print("  %-18s L%-5d %s" % (arq.name, i + 1, b[:76]))

print()
print("=" * 74)
print("3. ONDE O VALOR EXTRAIDO E GUARDADO POR DOCUMENTO")
print("=" * 74)
pista = re.compile(r'\[\s*"(dados|campos|extracao|extração|resultado|valores|info)"\s*\]')
for arq in sorted(Path(".").glob("*.py")):
    if any(x in arq.name for x in IGNORAR):
        continue
    linhas = ler(arq)
    hits = [(i, l) for i, l in enumerate(linhas)
            if pista.search(l) and "valor" in l.lower()]
    if not hits:
        continue
    print("\n  %s" % arq.name)
    for i, l in hits[:8]:
        print("    L%-5d %s" % (i + 1, l.strip()[:80]))

print()
print("=" * 74)
print("4. ESCALA: PAGO DIFERENTE DA GUIA")
print("=" * 74)
with db.cursor() as cur:
    cur.execute("SELECT COUNT(*) AS n FROM reembolsos")
    total = cur.fetchone()["n"]
    cur.execute(
        "SELECT COUNT(*) AS n FROM reembolsos "
        "WHERE valor_pago_jadlog IS NOT NULL AND valor_guia IS NOT NULL "
        "AND ABS(valor_pago_jadlog - valor_guia) > 0.02")
    difere = cur.fetchone()["n"]
    cur.execute(
        "SELECT COUNT(*) AS n FROM reembolsos "
        "WHERE valor_pago_jadlog IS NOT NULL AND valor_guia IS NOT NULL "
        "AND ABS(valor_pago_jadlog - valor_guia) <= 0.02")
    igual = cur.fetchone()["n"]
    cur.execute(
        "SELECT status, COUNT(*) AS n FROM reembolsos "
        "WHERE valor_pago_jadlog IS NOT NULL AND valor_guia IS NOT NULL "
        "AND ABS(valor_pago_jadlog - valor_guia) > 0.02 "
        "GROUP BY status ORDER BY n DESC")
    por_status = cur.fetchall()

print("  remessas totais   :", total)
print("  pago igual a guia :", igual)
print("  pago diferente    :", difere)
print()
print("  por status onde pago != guia:")
for r in por_status:
    print("    %-26s %4d" % (r["status"], r["n"]))
print()
print("  Ressalva: 'pago != guia' nao prova documento errado - a Jadlog")
print("  pode ter pago valor diferente do tributo por outros motivos.")
print("  O que prova e achar, na mesma pasta, outro comprovante cujo")
print("  valor bata com a guia. O bloco 3 mostra se isso e verificavel")
print("  sem reextrair nada.")
