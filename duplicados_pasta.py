# duplicados_pasta.py — lista pastas que guardam mais de uma copia identica
# do mesmo arquivo (mesmo hash). SOMENTE LEITURA: nao apaga, nao move nada.
#   python duplicados_pasta.py
#   python duplicados_pasta.py --verificar     (confere se os arquivos existem)
#   python duplicados_pasta.py --csv dups.csv  (grava o relatorio)
import argparse
import csv
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "reembolsos_v5.db"


def humano(n):
    if n is None:
        return "—"
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def main():
    ap = argparse.ArgumentParser(
        description="Lista copias identicas na mesma pasta. Nao apaga nada."
    )
    ap.add_argument(
        "--verificar",
        action="store_true",
        help="confere se cada caminho ainda existe no disco",
    )
    ap.add_argument(
        "--csv", metavar="ARQUIVO", help="grava o relatorio em CSV (utf-8 com BOM)"
    )
    args = ap.parse_args()

    if not BANCO.is_file():
        sys.exit(f"Banco nao encontrado: {BANCO}")

    con = sqlite3.connect(BANCO)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")  # trava qualquer gravacao

    linhas = list(
        con.execute("""
        SELECT c.numero_remessa, c.arquivo_id, c.caminho,
               a.nome_original, a.chave, a.tamanho_bytes
          FROM arquivo_caminho c
          JOIN arquivo a ON a.id = c.arquivo_id
         WHERE c.numero_remessa IS NOT NULL
         ORDER BY c.numero_remessa, c.arquivo_id, c.caminho
    """)
    )
    sem_pasta = con.execute(
        "SELECT COUNT(*) FROM arquivo_caminho WHERE numero_remessa IS NULL"
    ).fetchone()[0]
    con.close()

    grupos = {}
    for r in linhas:
        grupos.setdefault((r["numero_remessa"], r["arquivo_id"]), []).append(r)

    internos = {k: v for k, v in grupos.items() if len(v) > 1}

    pastas = sorted({k[0] for k in internos})
    sobra = sum(len(v) - 1 for v in internos.values())
    bytes_sobra = sum(
        (len(v) - 1) * (v[0]["tamanho_bytes"] or 0) for v in internos.values()
    )

    print(f"Banco: {BANCO.name}\n")
    print("=== TOTAIS ===")
    print(f"  caminhos registrados:        {len(linhas)}")
    print(f"  caminhos sem pasta:          {sem_pasta}")
    print(f"  pastas com copia identica:   {len(pastas)}")
    print(f"  grupos de arquivo repetido:  {len(internos)}")
    print(f"  copias excedentes:           {sobra}")
    print(f"  espaco em copias excedentes: {humano(bytes_sobra)}")

    if not internos:
        print("\nNenhuma pasta guarda duas copias identicas do mesmo arquivo.")
        return

    print("\n=== PASTAS AFETADAS ===")
    for pasta in pastas:
        do_grupo = {k: v for k, v in internos.items() if k[0] == pasta}
        n_sobra = sum(len(v) - 1 for v in do_grupo.values())
        b = sum((len(v) - 1) * (v[0]["tamanho_bytes"] or 0) for v in do_grupo.values())
        print(f"\n  {pasta}  ({n_sobra} copia(s) excedente(s), {humano(b)})")
        for (_, arquivo_id), itens in sorted(do_grupo.items()):
            a = itens[0]
            print(
                f"    hash {a['chave'][:12]}…  {a['nome_original']}  "
                f"{humano(a['tamanho_bytes'])}  {len(itens)}x"
            )
            for it in itens:
                marca = ""
                if args.verificar:
                    marca = (
                        " [existe]"
                        if Path(it["caminho"]).is_file()
                        else " [AUSENTE NO DISCO]"
                    )
                print(f"      {it['caminho']}{marca}")

    print("\n=== ARQUIVOS MAIS REPETIDOS ENTRE PASTAS (contexto) ===")
    con = sqlite3.connect(BANCO)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    for r in con.execute("""
        SELECT a.nome_original, a.tamanho_bytes,
               COUNT(*) AS copias,
               COUNT(DISTINCT c.numero_remessa) AS pastas
          FROM arquivo a JOIN arquivo_caminho c ON c.arquivo_id = a.id
         GROUP BY a.id HAVING COUNT(*) > 1
         ORDER BY copias DESC, a.nome_original LIMIT 15
    """):
        print(
            f"  {r['copias']:3}x em {r['pastas']:3} pasta(s)  "
            f"{r['nome_original']}  ({humano(r['tamanho_bytes'])})"
        )
    con.close()

    if args.csv:
        destino = Path(args.csv)
        with open(destino, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(
                [
                    "numero_remessa",
                    "arquivo_id",
                    "nome_original",
                    "chave",
                    "tamanho_bytes",
                    "copias_na_pasta",
                    "caminho",
                ]
            )
            for (pasta, arquivo_id), itens in sorted(internos.items()):
                for it in itens:
                    w.writerow(
                        [
                            pasta,
                            arquivo_id,
                            it["nome_original"],
                            it["chave"],
                            it["tamanho_bytes"],
                            len(itens),
                            it["caminho"],
                        ]
                    )
        print(f"\nRelatorio gravado em: {destino}")


if __name__ == "__main__":
    main()
