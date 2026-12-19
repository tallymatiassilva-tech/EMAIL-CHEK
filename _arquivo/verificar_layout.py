"""Verifica o aprendizado de layout: grava, le, e o que guarda.

1. Quem importa e chama layout_cache no projeto.
2. Tabelas de layout no banco: quantas linhas, quais colunas.
3. Se os layouts guardam campo util ou registro vazio.

Somente leitura.
"""
from pathlib import Path

import database as db

print("=" * 76)
print("1. QUEM USA layout_cache")
print("=" * 76)
for arq in sorted(Path.cwd().glob("*.py")):
    try:
        linhas = arq.read_text(
            encoding="utf-8-sig", errors="ignore"
        ).splitlines()
    except OSError:
        continue
    for i, l in enumerate(linhas, 1):
        b = l.strip()
        if b.startswith("#"):
            continue
        if "layout_cache" in b or "gravar_layout" in b or "buscar_layout" in b \
                or "aplicar_layout" in b or "obter_layout" in b:
            print("  %-26s L%-5d %s" % (arq.name, i, b[:74]))

print()
print("=" * 76)
print("2. TABELAS DE LAYOUT NO BANCO")
print("=" * 76)
with db.cursor() as cur:
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND (name LIKE '%layout%' OR name LIKE '%padrao%')"
    )
    tabelas = [r[0] for r in cur.fetchall()]

if not tabelas:
    print("  nenhuma tabela de layout no banco")
else:
    for nome in tabelas:
        with db.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM %s" % nome)
            total = cur.fetchone()[0]
            cur.execute("PRAGMA table_info(%s)" % nome)
            colunas = [r[1] for r in cur.fetchall()]
        print("  %s: %d linha(s)" % (nome, total))
        print("    colunas:", ", ".join(colunas))

        if not total:
            continue
        with db.cursor() as cur:
            cur.execute("SELECT * FROM %s LIMIT 3" % nome)
            amostra = cur.fetchall()
        for linha in amostra:
            d = dict(linha)
            print("    ---")
            for k, v in d.items():
                if k.lower() in ("conteudo", "campos", "dados", "json"):
                    texto = str(v)
                    print("      %-14s %s..." % (k, texto[:120]))
                    for chave in ("valor_reembolso", "data_reembolso",
                                  "valor_guia", "data_vencimento"):
                        print("        tem %-18s %s"
                              % (chave, "sim" if chave in texto else "nao"))
                else:
                    print("      %-14s %s" % (k, str(v)[:60]))

print()
print("=" * 76)
print("3. FUNCOES EXPORTADAS POR layout_cache")
print("=" * 76)
try:
    import layout_cache
    nomes = [n for n in dir(layout_cache) if not n.startswith("_")]
    for n in nomes:
        obj = getattr(layout_cache, n)
        if callable(obj):
            print("  ", n)
        else:
            print("  ", n, "=", repr(obj)[:50])
except Exception as e:
    print("  nao importou:", e)
