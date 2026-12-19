# status_v5.py — retrato do estado atual do reembolsos_v5.db
import sqlite3
from pathlib import Path

BANCO = Path(__file__).resolve().parent / "reembolsos_v5.db"
con = sqlite3.connect(BANCO)
con.row_factory = sqlite3.Row


def q(sql, args=()):
    return con.execute(sql, args).fetchone()[0]


print(f"Banco: {BANCO.name}\n")

print("=== VOLUME ===")
for tabela in (
    "arquivo",
    "arquivo_caminho",
    "arquivo_campo",
    "remessa",
    "comprovante",
    "comprovante_remessa",
):
    print(f"  {tabela:20} {q(f'SELECT COUNT(*) FROM {tabela}')}")

print("\n=== TIPOS EM arquivo ===")
for r in con.execute(
    "SELECT tipo_documento, COUNT(*) n FROM arquivo GROUP BY 1 ORDER BY n DESC"
):
    print(f"  {r['tipo_documento']:26} {r['n']}")

print("\n=== REMESSAS GRAVADAS ===")
linhas = list(
    con.execute(
        "SELECT numero_remessa, numero_nf, guia_arquivo_id, jadlog_arquivo_id "
        "FROM remessa ORDER BY numero_remessa"
    )
)
if not linhas:
    print("  nenhuma")
for r in linhas:
    guia = "guia OK" if r["guia_arquivo_id"] else "SEM GUIA"
    jad = "jadlog OK" if r["jadlog_arquivo_id"] else "SEM JADLOG"
    print(f"  {r['numero_remessa']:20} NF={r['numero_nf'] or '—':12} {guia:10} {jad}")

print("\n=== CAMPOS POR TIPO ===")
for r in con.execute("""
    SELECT a.tipo_documento, ac.campo, COUNT(*) n
      FROM arquivo_campo ac JOIN arquivo a ON a.id = ac.arquivo_id
     GROUP BY 1, 2 ORDER BY 1, n DESC
"""):
    print(f"  {r['tipo_documento']:24} {r['campo']:26} {r['n']}")

print("\n=== AMOSTRA DE arquivo_campo ===")
linhas = list(
    con.execute("""
    SELECT a.nome_original, ac.campo, ac.valor_texto, ac.valor_num,
           ac.valor_data, ac.confianca
      FROM arquivo_campo ac JOIN arquivo a ON a.id = ac.arquivo_id
     ORDER BY ac.arquivo_id, ac.campo LIMIT 20
""")
)
if not linhas:
    print("  vazio — a extracao nao gravou campos")
for r in linhas:
    valor = (
        r["valor_texto"]
        if r["valor_texto"] is not None
        else r["valor_num"]
        if r["valor_num"] is not None
        else r["valor_data"]
    )
    print(
        f"  {r['campo']:24} {str(valor):28} conf={r['confianca']}  "
        f"({r['nome_original']})"
    )

print("\n=== DIVERGENCIAS ===")
n = q("SELECT COUNT(*) FROM v_comprovante_divergente")
print(f"  comprovantes com soma diferente: {n}")

con.close()
