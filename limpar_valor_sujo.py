"""Limpa os registros com TEXTO em valor_guia.

CAUSA
  valor_guia e REAL, mas 9 registros guardam a string 'Valor da guia' —
  cabecalho lido como dado. E isso que quebra o Arrow no painel_ao_vivo:
  a coluna mistura numero e texto e o pyarrow tenta converter tudo em
  double.

POR QUE NULL E NAO ZERO
  NULL volta a significar "nao lido", e a remessa aparece como pendencia
  na tela. Zero seria mentira: afirmaria valor zero para uma guia que
  tem valor.

ESCOPO
  Padrao: limpa so as INCOMPLETA.
  As em status ja decidido (DIVERGENCIA_VALOR, PAGAMENTO_AGRUPADO,
  REVISAO_MANUAL) so entram com --todos, porque ali o valor participou
  de uma decisao e voce pode querer corrigir a mao em vez de anular.

USO
  python limpar_valor_sujo.py              # so mostra
  python limpar_valor_sujo.py --aplicar    # limpa as INCOMPLETA
  python limpar_valor_sujo.py --aplicar --todos
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
TODOS = "--todos" in sys.argv


def l(c="-", n=68):
    print(c * n)


try:
    import config
    DB = Path(str(config.DB_PATH))
except Exception as e:
    sys.exit("config indisponivel: %s" % e)

if not DB.is_file():
    sys.exit("banco nao encontrado: %s" % DB)

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

print()
l("=")
print("1. ANTES")
l("=")

for r in con.execute(
        "SELECT typeof(valor_guia) t, COUNT(*) n FROM reembolsos "
        "GROUP BY 1 ORDER BY 2 DESC"):
    print("  %-6s %d" % (r["t"], r["n"]))

linhas = con.execute(
    "SELECT numero_remessa, status, valor_guia, cliente "
    "FROM reembolsos WHERE typeof(valor_guia)='text' "
    "ORDER BY status, numero_remessa").fetchall()

print()
print("  %d registro(s) com texto em valor_guia:" % len(linhas))
for r in linhas:
    print("     %-16s %-20s %-16r %s"
          % (r["numero_remessa"], str(r["status"])[:20],
             r["valor_guia"], (r["cliente"] or "")[:22]))

conferidos = [r for r in linhas if str(r["status"]) == "CONFERIDO"]
if conferidos:
    print()
    print("  ATENCAO: %d em CONFERIDO. Anular muda registro ja aprovado."
          % len(conferidos))
    print("  Abortando por seguranca.")
    raise SystemExit(1)

alvos = linhas if TODOS else [
    r for r in linhas if str(r["status"]) == "INCOMPLETA"
]

fora = len(linhas) - len(alvos)
print()
print("  alvos agora: %d" % len(alvos))
if fora:
    print("  fora do alvo: %d em status decidido (use --todos)" % fora)

if not alvos:
    print()
    print("  nada a limpar.")
    raise SystemExit(0)

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python limpar_valor_sujo.py --aplicar")
    if fora:
        print("  (inclua --todos para alcancar os %d restantes)" % fora)
    raise SystemExit(0)

print()
l("=")
print("2. BACKUP E LIMPEZA")
l("=")

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = DB.with_name("%s_bak_%s%s" % (DB.stem, stamp, DB.suffix))
origem = sqlite3.connect(str(DB))
destino = sqlite3.connect(str(bak))
origem.backup(destino)
destino.close()
origem.close()
print("  backup: %s" % bak.name)

n = 0
for r in alvos:
    con.execute("UPDATE reembolsos SET valor_guia=NULL WHERE numero_remessa=?",
                (r["numero_remessa"],))
    n += 1
con.commit()
print("  %d registro(s) anulado(s)" % n)

print()
l("=")
print("3. DEPOIS")
l("=")
for r in con.execute(
        "SELECT typeof(valor_guia) t, COUNT(*) n FROM reembolsos "
        "GROUP BY 1 ORDER BY 2 DESC"):
    print("  %-6s %d" % (r["t"], r["n"]))

resta = con.execute(
    "SELECT COUNT(*) FROM reembolsos WHERE typeof(valor_guia)='text'"
).fetchone()[0]
print()
if resta:
    print("  ainda ha %d com texto (status decidido). Use --todos." % resta)
else:
    print("  coluna limpa: o Arrow nao precisa mais se autocorrigir")

con.close()
print()
print("Reinicie o Streamlit para o painel reler os dados.")
