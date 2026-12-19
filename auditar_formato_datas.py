"""Como as datas estao gravadas, de verdade.

1. Formato de cada campo de data: ISO, DD/MM/YYYY, lixo
2. Registros com valor nao-data (rotulo do PDF no lugar do valor)
3. Quantas comparacoes de divergencia de data estao erradas por
   comparacao alfabetica
4. Diametro real calculado em Python, nao por MIN/MAX de texto
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"

CAMPOS = ["data_emissao", "data_vencimento", "data_pagamento_jadlog",
          "data_reembolso_cliente", "data_importacao"]


def classificar(v):
    """Devolve iso, br (DD/MM/YYYY), iso_datetime ou lixo."""
    s = str(v).strip()
    if not s:
        return "vazio", None
    try:
        datetime.strptime(s[:10], "%Y-%m-%d")
        return ("iso_datetime" if len(s) > 10 else "iso"), s[:10]
    except ValueError:
        pass
    try:
        d = datetime.strptime(s[:10], "%d/%m/%Y")
        return "br", d.strftime("%Y-%m-%d")
    except ValueError:
        pass
    return "lixo", None


con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
total = con.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]

print("=" * 78)
print("1. FORMATO DE CADA CAMPO DE DATA")
print("=" * 78)
print("  total: %d remessas" % total)

datas_ok = {}
for campo in CAMPOS:
    contagem = {}
    exemplos_lixo = []
    minimo, maximo = None, None
    for r in con.execute("SELECT %s AS v FROM reembolsos" % campo):
        tipo, iso = classificar(r["v"])
        contagem[tipo] = contagem.get(tipo, 0) + 1
        if tipo == "lixo" and len(exemplos_lixo) < 4:
            exemplos_lixo.append(repr(r["v"])[:38])
        if iso:
            minimo = iso if minimo is None else min(minimo, iso)
            maximo = iso if maximo is None else max(maximo, iso)
    datas_ok[campo] = (minimo, maximo)
    print()
    print("  %s" % campo)
    for tipo in ("iso", "iso_datetime", "br", "vazio", "lixo"):
        if contagem.get(tipo):
            print("      %-14s %4d" % (tipo, contagem[tipo]))
    if minimo:
        print("      intervalo real: %s ate %s" % (minimo, maximo))
    for e in exemplos_lixo:
        print("      lixo: %s" % e)

print()
print("=" * 78)
print("2. LIXO DETALHADO")
print("=" * 78)
achou = False
for campo in CAMPOS:
    for r in con.execute(
        "SELECT numero_remessa, %s AS v FROM reembolsos "
        "WHERE %s IS NOT NULL AND TRIM(%s) <> ''" % (campo, campo, campo)
    ):
        tipo, _ = classificar(r["v"])
        if tipo == "lixo":
            achou = True
            print("  %-18s %-26s %r" % (r["numero_remessa"], campo, r["v"]))
if not achou:
    print("  nenhum valor nao-data encontrado")

print()
print("=" * 78)
print("3. CONCILIACAO DE DATA: texto x data real")
print("=" * 78)
div_texto = 0
div_data = 0
exemplos = []
for r in con.execute("""
    SELECT numero_remessa, data_pagamento_jadlog AS pg,
           data_reembolso_cliente AS rb
    FROM reembolsos
    WHERE data_pagamento_jadlog IS NOT NULL
      AND TRIM(data_pagamento_jadlog) <> ''
      AND data_reembolso_cliente IS NOT NULL
      AND TRIM(data_reembolso_cliente) <> ''
"""):
    tp, ip = classificar(r["pg"])
    tr, ir = classificar(r["rb"])
    if not ip or not ir:
        continue
    if str(r["rb"]).strip() < str(r["pg"]).strip():
        div_texto += 1
    if ir < ip:
        div_data += 1
        if len(exemplos) < 6:
            exemplos.append((r["numero_remessa"], ip, ir))
print("  pares comparaveis        : %d" % (
    con.execute("""
        SELECT COUNT(*) FROM reembolsos
        WHERE data_pagamento_jadlog IS NOT NULL
          AND TRIM(data_pagamento_jadlog) <> ''
          AND data_reembolso_cliente IS NOT NULL
          AND TRIM(data_reembolso_cliente) <> ''
    """).fetchone()[0]))
print("  reembolso < pagamento (texto) : %d" % div_texto)
print("  reembolso < pagamento (data)  : %d" % div_data)
if div_texto != div_data:
    print()
    print("  DIVERGENCIA: a comparacao de texto erra em %d caso(s)."
          % abs(div_texto - div_data))
    for rem, pg, rb in exemplos:
        print("    %-18s pago %s  reembolsado %s" % (rem, pg, rb))
con.close()

print()
print("=" * 78)
print("4. VEREDITO")
print("=" * 78)
iso_todos = all(
    datas_ok[c][0] and datas_ok[c][0][:4] >= "2000"
    for c in CAMPOS if datas_ok[c][0]
)
print("  Se os campos estao em DD/MM/YYYY, MIN/MAX e comparacao de")
print("  string mentem. O conserto e gravar ISO no pipeline ou")
print("  normalizar na leitura. Nao e no exportar.")
print()
print("fim. nada foi alterado.")
