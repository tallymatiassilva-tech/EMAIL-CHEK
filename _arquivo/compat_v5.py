# compat_v5.py — confronta os modulos de leitura com o schema v5
import sqlite3
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "reembolsos_v5.db"
BASE = RAIZ / "data" / "Reembolsos"

con = sqlite3.connect(BANCO)
con.row_factory = sqlite3.Row

print("=== tipo_documento registrados ===")
for r in con.execute(
    "SELECT tipo_documento, COUNT(*) n FROM tipo_campo "
    "GROUP BY tipo_documento ORDER BY 1"
):
    print(f"  {r['tipo_documento']:24} {r['n']} campo(s)")

print("\n=== campos registrados ===")
for r in con.execute(
    "SELECT tipo_documento, campo, papel, tipo_valor FROM tipo_campo "
    "ORDER BY tipo_documento, papel DESC, campo"
):
    print(
        f"  {r['tipo_documento']:22} {r['campo']:26} {r['papel']:10} {r['tipo_valor']}"
    )

print("\n=== chaves estrangeiras de arquivo_campo ===")
fks = list(con.execute('PRAGMA foreign_key_list("arquivo_campo")'))
if not fks:
    print("  nenhuma")
for r in fks:
    print(f"  {r['from']} -> {r['table']}.{r['to']}")

print("\n=== chave primaria de arquivo_campo ===")
for r in con.execute('PRAGMA table_info("arquivo_campo")'):
    if r["pk"]:
        print(f"  {r['name']} (posicao {r['pk']})")

# ------------------------------------------------ o que o app devolve
from document_classifier import classificar

print("\n=== classificar() em amostras reais ===")
amostra = {}
limite_por_tipo = 1
for pasta in sorted(BASE.iterdir()):
    if not pasta.is_dir() or pasta.name == "_duplicados_quarentena":
        continue
    for f in sorted(pasta.iterdir()):
        if not f.is_file() or f.suffix.lower() not in {".pdf", ".jpg", ".jpeg", ".png"}:
            continue
        try:
            tipo, conf = classificar(f)
        except Exception as e:
            print(f"  erro: {f.name}: {e}")
            continue
        chave = str(tipo)
        if len(amostra.setdefault(chave, [])) < limite_por_tipo:
            amostra[chave].append((f, conf))

for tipo, itens in sorted(amostra.items()):
    for f, conf in itens:
        print(f"  {tipo:24} conf={conf:.2f}  {f.name}")
    if tipo not in [
        r["tipo_documento"]
        for r in con.execute("SELECT DISTINCT tipo_documento FROM tipo_campo")
    ]:
        print(f"    ^ ATENCAO: '{tipo}' nao existe em tipo_campo")

# ------------------------------------------------ campos extraidos
from pdf_reader import extrair_por_tipo

print("\n=== extrair_por_tipo() em 1 documento por tipo ===")
registrados = {
    r["tipo_documento"]: {
        x["campo"]
        for x in con.execute(
            "SELECT campo FROM tipo_campo WHERE tipo_documento = ?",
            (r["tipo_documento"],),
        )
    }
    for r in con.execute("SELECT DISTINCT tipo_documento FROM tipo_campo")
}

for tipo, itens in sorted(amostra.items()):
    for f, _ in itens:
        t0 = time.time()
        try:
            dados = extrair_por_tipo(f, tipo)
        except Exception as e:
            print(f"  {tipo}: FALHA {e}")
            continue
        dur = time.time() - t0
        devolvidos = {
            k
            for k in dados
            if k not in ("texto", "_rotulos", "estados", "completo", "formato")
        }
        esperados = registrados.get(tipo, set())
        print(f"\n  {tipo}  ({dur:.1f}s)  {f.name}")
        print(f"    devolve:   {sorted(devolvidos)}")
        print(f"    registrado:{sorted(esperados)}")
        sobra = devolvidos - esperados
        falta = esperados - devolvidos
        if sobra:
            print(f"    NAO REGISTRADO (seria descartado): {sorted(sobra)}")
        if falta:
            print(f"    REGISTRADO MAS NAO EXTRAIDO: {sorted(falta)}")
        if not sobra and not falta:
            print("    compatibilidade exata")
        break

con.close()
