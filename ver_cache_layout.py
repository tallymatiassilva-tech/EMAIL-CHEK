"""Mostra o que o layout_cache realmente aprendeu.

Uso:
    python ver_cache_layout.py
    python ver_cache_layout.py data\Reembolsos\18131502350239\comprovante_cliente_image003.jpg

Sem argumento: lista o modulo, a tabela e a contagem por tipo.
Com arquivo: mostra se aquele arquivo ja esta no cache e com que tipo.
"""
import json
import sqlite3
import sys
from pathlib import Path

import layout_cache
from config import CONFIANCA_MINIMA_LAYOUT, DB_PATH

print("=" * 68)
print("MODULO")
print("=" * 68)
print("  arquivo  :", getattr(layout_cache, "__file__", "?"))
print("  publicas :", [n for n in dir(layout_cache) if not n.startswith("_")])
print("  limite de confianca no config:", CONFIANCA_MINIMA_LAYOUT)

print()
print("=" * 68)
print("BANCO")
print("=" * 68)
if not Path(DB_PATH).is_file():
    print("  banco nao encontrado:", DB_PATH)
else:
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    tabelas = [
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    ]
    alvo = [t for t in tabelas if "layout" in t.lower() or "cache" in t.lower()]
    print("  tabelas com layout/cache:", alvo or "nenhuma")
    for t in alvo:
        total = con.execute("SELECT COUNT(*) FROM \"%s\"" % t).fetchone()[0]
        print()
        print("  tabela %s: %d registro(s)" % (t, total))
        cols = [
            r[1]
            for r in con.execute('PRAGMA table_info("%s")' % t).fetchall()
        ]
        print("    colunas:", cols)
        for col in ("tipo", "tipo_doc", "tipo_documento", "tipo_detectado"):
            if col in cols:
                print("    por tipo:")
                for r in con.execute(
                    'SELECT "%s", COUNT(*) FROM "%s" GROUP BY 1 ORDER BY 2 DESC'
                    % (col, t)
                ):
                    print("      %-30s %d" % (r[0], r[1]))
                break
    con.close()

print()
print("=" * 68)
print("ARQUIVO ESPECIFICO")
print("=" * 68)
if len(sys.argv) < 2:
    print("  (nenhum arquivo informado)")
    print("  uso: python ver_cache_layout.py <caminho-do-arquivo>")
else:
    alvo = Path(sys.argv[1])
    if not alvo.is_file():
        print("  nao achei:", alvo)
    else:
        from document_classifier import classificar
        from ocr_engine import extrair_texto

        texto = extrair_texto(alvo) or ""
        print("  arquivo  :", alvo.name)
        print("  texto    :", len(texto), "caracteres")

        do_cache = layout_cache.buscar_tipo_por_hash(texto)
        print("  no cache :", do_cache or "NAO esta no cache")

        tipo, conf = classificar(alvo)
        print("  classificar:", tipo, "(%.0f%%)" % conf)

        if do_cache:
            print()
            print("  ==> o tipo veio do cache, nao de regra")
        else:
            print()
            print("  ==> o tipo veio de regra (DARE, sinais, direcao ou pontuacao)")
