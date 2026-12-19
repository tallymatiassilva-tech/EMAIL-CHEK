"""Acha e zera valores nao numericos nas colunas de dinheiro.

CAUSA DA CONSULTA QUEBRADA
  _dashboard() soma valor_reembolso_cliente com sum(). Alguns registros
  tem o TEXTO "Reembolso do cliente" nessa coluna. int + str -> TypeError,
  e a aba Dashboard cai, derrubando a tela Consulta.
  O mesmo dado quebra o Arrow do st.dataframe.

O QUE FAZ
  1. Percorre as colunas numericas e lista as celulas que nao convertem.
  2. Mostra os pontos do main.py que somam essas colunas.
  3. Com --aplicar: backup do .db e zera (NULL) so as celulas invalidas.
     As validas nao sao tocadas, nem reformatadas.

NAO MEXE EM
  status, textos, caminhos, datas, nem na estrutura da tabela.

USO
  python limpar_valores.py            # so diagnostica
  python limpar_valores.py --aplicar  # grava, com backup
"""
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv

COLUNAS = [
    "valor_guia",
    "valor_pago_jadlog",
    "valor_reembolso_cliente",
    "valor_reembolso_esperado",
    "dias_reembolso",
    "score",
    "cnpj_divergente",
]


def acha_db():
    for cand in (Path("data") / "reembolsos.db", Path("reembolsos.db")):
        if cand.is_file():
            return cand
    achados = sorted(Path(".").glob("*.db"),
                     key=lambda p: p.stat().st_size, reverse=True)
    if achados:
        return achados[0]
    sys.exit("banco nao encontrado")


def num(bruto):
    """Converte para float. Devolve None quando nao da."""
    if bruto is None:
        return None
    if isinstance(bruto, (int, float)):
        return float(bruto)
    s = str(bruto).strip()
    if not s:
        return None
    s = s.replace("R$", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


DB = acha_db()
print("=" * 74)
print("BANCO: %s" % DB.resolve())
print("=" * 74)

con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True, timeout=20)
con.row_factory = sqlite3.Row
cols = [r[1] for r in con.execute("PRAGMA table_info(reembolsos)")]
presentes = [c for c in COLUNAS if c in cols]

print("  colunas numericas verificadas: %s" % ", ".join(presentes))
print()

total_ruim = 0
ruins = {}

for col in presentes:
    linhas = con.execute(
        "SELECT id, numero_remessa, %s AS v FROM reembolsos "
        "WHERE %s IS NOT NULL AND TRIM(CAST(%s AS TEXT)) <> ''"
        % (col, col, col)).fetchall()
    invalidas = [(r["id"], r["numero_remessa"], r["v"])
                 for r in linhas if num(r["v"]) is None]
    if not invalidas:
        continue
    total_ruim += len(invalidas)
    ruins[col] = invalidas
    print("  %-28s %d celula(s) invalida(s)" % (col, len(invalidas)))
    vistos = {}
    for _, _, v in invalidas:
        vistos[str(v)[:40]] = vistos.get(str(v)[:40], 0) + 1
    for texto, qtd in sorted(vistos.items(), key=lambda x: -x[1])[:6]:
        print("      %-42r  x%d" % (texto, qtd))
    print("      exemplos de remessa:")
    for _, rem, v in invalidas[:5]:
        print("        %-18s %r" % (rem, v))

limpos = sum(1 for _ in con.execute(
    "SELECT 1 FROM reembolsos WHERE %s IS NOT NULL" % presentes[0])) if presentes else 0
con.close()

print()
print("  registros na tabela: %d" % limpos)
print("  celulas invalidas  : %d" % total_ruim)

# ------------------------------------------------------------------ main.py
m = Path("main.py")
if m.is_file():
    print()
    print("=" * 74)
    print("PONTOS QUE SOMAM ESSAS COLUNAS (main.py)")
    print("=" * 74)
    for k, l in enumerate(m.read_text(encoding="utf-8-sig").splitlines(), 1):
        s = l.strip()
        if ("sum(" in s and any(c in s for c in presentes)) or \
           (any(c in s for c in presentes) and "_reais(" in s):
            print("  %4d | %s" % (k, s[:92]))

if not total_ruim:
    print()
    print("Nenhuma celula invalida. A tela Consulta nao quebra por valor.")
    raise SystemExit(0)

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python limpar_valores.py --aplicar")
    raise SystemExit(0)

# ------------------------------------------------------------------ aplicar
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = DB.with_suffix(".db.bak_valores_%s" % stamp)
shutil.copy2(DB, bak)
print()
print("backup: %s" % bak.name)

con = sqlite3.connect(DB, timeout=30)
try:
    for col, invalidas in ruins.items():
        ids = [i for i, _, _ in invalidas]
        marcadores = ",".join("?" for _ in ids)
        con.execute(
            "UPDATE reembolsos SET %s = NULL WHERE id IN (%s)" % (col, marcadores),
            ids)
        print("  %-28s %d celula(s) zerada(s)" % (col, len(ids)))
    con.commit()
finally:
    con.close()

print()
print("=" * 74)
print("CONFERENCIA")
print("=" * 74)
con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True, timeout=20)
restantes = 0
for col in presentes:
    for (v,) in con.execute(
            "SELECT %s FROM reembolsos WHERE %s IS NOT NULL" % (col, col)):
        if num(v) is None:
            restantes += 1
con.close()
print("  celulas invalidas restantes: %d" % restantes)
if restantes == 0:
    print()
    print("Pronto. Reinicie o Streamlit (Ctrl+C) e abra a Consulta.")
else:
    print("  ainda ha valores fora do padrao; cole esta saida.")
