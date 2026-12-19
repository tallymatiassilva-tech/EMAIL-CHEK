"""O reprocessamento apagou a data de importacao original?

1. Quantas remessas tem data_importacao == data_atualizacao
2. A distribuicao de data_importacao por mes
3. Se dias_reembolso continua calculavel
4. Compara com o backup de 04/12
"""
import sqlite3
import sys
from pathlib import Path
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"

BACKUP = Path("data") / "reembolsos_antes_122641.db"


def analisar(rotulo, caminho):
    if not caminho.is_file():
        print("  %s: arquivo ausente" % rotulo)
        return
    con = sqlite3.connect(str(caminho))
    con.row_factory = sqlite3.Row
    print()
    print("  %s  (%s)" % (rotulo, caminho.name))
    try:
        total = con.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]
        iguais = con.execute("""
            SELECT COUNT(*) FROM reembolsos
            WHERE data_importacao IS NOT NULL
              AND data_atualizacao IS NOT NULL
              AND data_importacao = data_atualizacao
        """).fetchone()[0]
        print("    remessas                 : %d" % total)
        print("    importacao == atualizacao: %d (%.1f%%)"
              % (iguais, iguais / total * 100 if total else 0))
        print()
        print("    importacao por mes:")
        for r in con.execute("""
            SELECT substr(data_importacao, 1, 7) AS mes, COUNT(*) AS n
            FROM reembolsos
            WHERE data_importacao IS NOT NULL AND data_importacao <> ''
            GROUP BY mes ORDER BY mes DESC LIMIT 14
        """):
            print("      %-10s %4d" % (r["mes"], r["n"]))
    except Exception as e:
        print("    erro: %s" % e)
    con.close()


print("=" * 78)
print("DATA DE IMPORTACAO: ATUAL x BACKUP")
print("=" * 78)
analisar("ATUAL", DB)
analisar("BACKUP 04/12", BACKUP)

print()
print("=" * 78)
print("LEITURA")
print("=" * 78)
print("  Se no BACKUP a importacao for variada (ago, set, out, nov) e no")
print("  ATUAL tudo estiver em 2026-12, o reprocessamento reescreveu a")
print("  data original. aging e dias_reembolso ficam comprometidos.")
print("fim. nada foi alterado.")
