"""Tres perguntas curtas, saida curta para nao ser cortada.

1. O que ficou gravado nas 4 colunas depois do --aplicar.
2. outlook_reader.py L440-545: como o nome e escolhido e como grava.
3. coletar.py L180-215 e a tabela email_processado.

Somente leitura.
"""
from pathlib import Path

import database as db

COLUNAS = ("autenticacao_cliente", "id_transacao_cliente",
           "autenticacao_jadlog", "nosso_numero_jadlog")


def regiao(nome, ini, fim):
    arq = Path(nome)
    if not arq.is_file():
        print("  %s nao encontrado" % nome)
        return
    linhas = arq.read_text(encoding="utf-8-sig",
                           errors="ignore").splitlines()
    print("  %s  (L%d-%d de %d)" % (nome, ini, fim, len(linhas)))
    for i in range(max(0, ini - 1), min(len(linhas), fim)):
        t = linhas[i].rstrip()
        if t.strip():
            print("%5d | %s" % (i + 1, t[:88]))


print("=" * 72)
print("1. O QUE FICOU GRAVADO")
print("=" * 72)
with db.cursor() as cur:
    cur.execute("SELECT COUNT(*) AS n FROM reembolsos")
    total = cur.fetchone()["n"]
print("  remessas:", total)
for c in COLUNAS:
    with db.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS n FROM reembolsos "
            "WHERE %s IS NOT NULL AND TRIM(%s) <> ''" % (c, c))
        n = cur.fetchone()["n"]
    print("  %-24s %4d" % (c, n))

print()
print("  amostra de autenticacao_cliente:")
with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, autenticacao_cliente FROM reembolsos "
        "WHERE autenticacao_cliente IS NOT NULL "
        "AND TRIM(autenticacao_cliente) <> '' LIMIT 12")
    linhas = cur.fetchall()
so_dig = 0
for r in linhas:
    v = str(r["autenticacao_cliente"])
    if v.isdigit():
        so_dig += 1
        print("    %-18s %-26s [SO DIGITOS]" % (r["numero_remessa"], v[:26]))
    else:
        print("    %-18s %s" % (r["numero_remessa"], v[:30]))
print("    so digitos: %d de %d" % (so_dig, len(linhas)))

print()
print("=" * 72)
print("2. outlook_reader: NOME E GRAVACAO")
print("=" * 72)
regiao("outlook_reader.py", 440, 545)

print()
print("=" * 72)
print("3. coletar.py E email_processado")
print("=" * 72)
regiao("coletar.py", 175, 215)
print()
with db.cursor() as cur:
    cur.execute("SELECT COUNT(*) AS n FROM email_processado")
    print("  email_processado: %s linha(s)" % cur.fetchone()["n"])
    cur.execute("PRAGMA table_info(email_processado)")
    cols = [r["name"] for r in cur.fetchall()]
    print("  colunas:", cols)
    cur.execute("SELECT * FROM email_processado LIMIT 2")
    for r in cur.fetchall():
        print("  amostra:", {k: str(r[k])[:24] for k in r.keys()})
print()
for nome in ("outlook_reader.py", "coletar.py", "lote.py", "menu_console.py"):
    arq = Path(nome)
    if not arq.is_file():
        continue
    for i, l in enumerate(
            arq.read_text(encoding="utf-8-sig",
                          errors="ignore").splitlines(), 1):
        if "email_processado" in l:
            print("  %-20s L%-5d %s" % (nome, i, l.strip()[:70]))
