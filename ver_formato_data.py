"""Descobre o formato de data do projeto antes do patch.

POR QUE
  O patch vai preencher data_reembolso. Se o formato nao bater com o que
  ja esta gravado, comparacoes de data como data_reemb < data_pg em
  _pendencias_de_divergencia passam a errar silenciosamente, porque sao
  comparacoes de texto.

RESPONDE
  1. que formato existe hoje nas colunas de data do banco
  2. que formato _data_extenso devolve, chamada direto
  3. qual formato usar no patch

SOMENTE LEITURA.
"""
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def linha(c="-", n=72):
    print(c * n)


PADROES = [
    ("ISO  aaaa-mm-dd", r"^\d{4}-\d{2}-\d{2}"),
    ("DMY  dd/mm/aaaa", r"^\d{2}/\d{2}/\d{4}$"),
    ("D-M  dd-mm-aaaa", r"^\d{2}-\d{2}-\d{4}$"),
    ("outro", r"."),
]


def classifica(v):
    s = str(v).strip()
    for rot, pad in PADROES:
        if re.match(pad, s):
            return rot
    return "vazio"


# ================================================================ 1
print()
linha("=")
print("1. FORMATO REAL NO BANCO")
linha("=")

DB = None
try:
    import config
    for nome in ("DB_PATH", "CAMINHO_DB"):
        v = getattr(config, nome, None)
        if v and Path(str(v)).is_file():
            DB = Path(str(v))
            break
except Exception as e:
    print("  config: %s" % e)

if DB is None:
    print("  banco nao encontrado pelo config")
else:
    print("  banco: %s" % DB)
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    COLS = ("data_vencimento", "data_emissao", "data_pagamento_jadlog",
            "data_reembolso_cliente")
    try:
        for col in COLS:
            try:
                rows = con.execute(
                    "SELECT %s FROM reembolsos WHERE %s IS NOT NULL "
                    "AND TRIM(%s) <> '' LIMIT 400" % (col, col, col)
                ).fetchall()
            except Exception as e:
                print("  %-24s erro: %s" % (col, e))
                continue
            if not rows:
                print("  %-24s nenhum valor gravado" % col)
                continue
            cont = Counter(classifica(r[0]) for r in rows)
            print("  %-24s %d valor(es) -> %s"
                  % (col, len(rows), dict(cont)))
            exemplos = [str(r[0]) for r in rows[:3]]
            print("  %-24s exemplos: %s" % ("", ", ".join(exemplos)))
    finally:
        con.close()

# ================================================================ 2
print()
linha("=")
print("2. O QUE _data_extenso DEVOLVE")
linha("=")

try:
    import pdf_reader
    fn = getattr(pdf_reader, "_data_extenso", None)
    if fn is None:
        print("  _data_extenso nao existe em pdf_reader")
    else:
        import inspect
        print("  assinatura: %s" % str(inspect.signature(fn)))
        print()
        AMOSTRAS = [
            "Data do reembolso 21/08/2026",
            "Pago em 21 de agosto de 2026",
            "21/agosto/2026",
        ]
        for a in AMOSTRAS:
            rot = {}
            try:
                r = fn(a, rot, "data_reembolso")
            except TypeError:
                try:
                    r = fn(a)
                except Exception as e:
                    r = "ERRO %s" % type(e).__name__
            except Exception as e:
                r = "ERRO %s" % type(e).__name__
            print("  %-30r -> %-14r  rotulo=%r"
                  % (a[:28], r, rot.get("data_reembolso")))
except Exception as e:
    print("  pdf_reader indisponivel: %s: %s" % (type(e).__name__, e))

# ================================================================ 3
print()
linha("=")
print("3. RECOMENDACAO")
linha("=")
print("  Use no patch o MESMO formato que aparece na secao 1 para")
print("  data_reembolso_cliente.")
print()
print("  Se a secao 1 mostrar ISO (aaaa-mm-dd):")
print("      campos['data_reembolso'] = data_extenso(texto)")
print()
print("  Se mostrar DMY (dd/mm/aaaa):")
print('      campos["data_reembolso"] = data_extenso(texto, formato="dmy")')
print()
print("  Se a secao 2 devolver algo diferente do que esta no banco, isso")
print("  explica por que _data_extenso nao serviu: ela produz um formato")
print("  que a comparacao de datas nao espera.")
print()
print("fim. nada foi alterado.")
