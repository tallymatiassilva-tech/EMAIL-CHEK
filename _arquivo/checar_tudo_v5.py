# checar_tudo_v5.py — estado real do banco e das pastas. Nao altera nada.
import sqlite3
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "reembolsos_v5.db"
BASE = RAIZ / "data" / "Reembolsos"

print("=== 1. PASTAS ===")
if BASE.is_dir():
    pastas = [
        p
        for p in sorted(BASE.iterdir())
        if p.is_dir() and p.name != "_duplicados_quarentena"
    ]
    print(f"  pastas de remessa: {len(pastas)}")
    for p in pastas[:10]:
        docs = [f for f in p.iterdir() if f.is_file()]
        print(f"    {p.name}: {len(docs)} arquivo(s)")
else:
    print(f"  PASTA NAO ENCONTRADA: {BASE}")

print("\n=== 2. BANCO ===")
if not BANCO.is_file():
    print(f"  {BANCO.name} NAO EXISTE — o app nao tem dados.")
    raise SystemExit

con = sqlite3.connect(BANCO)
con.row_factory = sqlite3.Row
tabelas = [
    r[0]
    for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
]
for t in tabelas:
    n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
    print(f"  {t:24} {n:>7}")

print("\n=== 3. PROBLEMAS ===")
problemas = 0

if "arquivo" in tabelas:
    pend = con.execute(
        "SELECT COUNT(*) FROM arquivo WHERE tipo_documento='PENDENTE'"
    ).fetchone()[0]
    print(f"  em PENDENTE: {pend}")
    if pend:
        problemas += 1

if "arquivo_caminho" in tabelas:
    orfaos = [
        r["caminho"]
        for r in con.execute("SELECT caminho FROM arquivo_caminho")
        if not Path(r["caminho"]).is_file()
    ]
    print(f"  caminhos mortos (arquivo apagado): {len(orfaos)}")
    for c in orfaos[:5]:
        print(f"    {c}")
    if orfaos:
        problemas += 1

if "arquivo_campo" in tabelas:
    sem = con.execute("""
        SELECT COUNT(*) FROM arquivo a
         WHERE a.tipo_documento NOT IN ('PENDENTE','PLANILHA_AUXILIAR')
           AND NOT EXISTS (SELECT 1 FROM arquivo_campo ac WHERE ac.arquivo_id = a.id)
    """).fetchone()[0]
    print(f"  documentos sem nenhum campo extraido: {sem}")

for t in ("comprovante", "comprovante_remessa"):
    if t in tabelas:
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        if n == 0:
            print(f"  {t}: VAZIA (a alocacao ainda nao rodou)")

if "layout_treinado" in tabelas:
    n = con.execute("SELECT COUNT(*) FROM layout_treinado").fetchone()[0]
    print(f"  layout aprendido: {n} linha(s)" + ("  (zerado)" if n == 0 else ""))

print("\n=== 4. VEREDITO ===")
if problemas == 0:
    print("  Banco consistente com as pastas.")
else:
    print(f"  {problemas} problema(s) encontrado(s) — veja a secao 3.")
con.close()
