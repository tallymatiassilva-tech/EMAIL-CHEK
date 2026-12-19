# corrigir_tipo_campo.py — completa tipo_campo do v5 com os campos que a
# extracao devolve e o schema nao registra. Padrao: simulacao.
#   python corrigir_tipo_campo.py            (mostra o plano)
#   python corrigir_tipo_campo.py --executar (grava)

import argparse
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "reembolsos_v5.db"

# (tipo_documento, campo_novo, (tipo_modelo, campo_modelo))
# papel e tipo_valor sao copiados do campo modelo, para usar valores validos.
ADICIONAR = [
    ("GUIA_FISCAL", "cliente", ("COMPROVANTE_REEMBOLSO", "nome_pagador")),
    ("GUIA_FISCAL", "tributo", ("COMPROVANTE_JADLOG", "beneficiario")),
    ("COMPROVANTE_JADLOG", "nome_pagador", ("COMPROVANTE_REEMBOLSO", "nome_pagador")),
]

TESTE_TIPO = "DOCUMENTO_DESCONHECIDO"


def colunas(con, tabela):
    return [r[1] for r in con.execute(f'PRAGMA table_info("{tabela}")')]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--executar", action="store_true")
    args = ap.parse_args()

    if not BANCO.is_file():
        sys.exit("Banco v5 nao encontrado. Rode criar_v5.py primeiro.")

    con = sqlite3.connect(BANCO)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")

    print(f"{'EXECUCAO' if args.executar else 'SIMULACAO'}")
    print(f"Banco: {BANCO.name}\n")

    print("=== tipo_campo: colunas ===")
    print(f"  {', '.join(colunas(con, 'tipo_campo'))}")

    print("\n=== valores de papel ===")
    for r in con.execute(
        "SELECT papel, COUNT(*) n FROM tipo_campo GROUP BY papel ORDER BY n DESC"
    ):
        print(f"  {r['papel']:14} {r['n']}")

    print("\n=== valores de tipo_valor ===")
    for r in con.execute(
        "SELECT tipo_valor, COUNT(*) n FROM tipo_campo "
        "GROUP BY tipo_valor ORDER BY n DESC"
    ):
        print(f"  {r['tipo_valor']:14} {r['n']}")

    print("\n=== chaves estrangeiras ===")
    for tabela in ("arquivo", "arquivo_campo"):
        fks = list(con.execute(f'PRAGMA foreign_key_list("{tabela}")'))
        if not fks:
            print(f"  {tabela}: nenhuma")
        for r in fks:
            print(f"  {tabela}.{r['from']} -> {r['table']}.{r['to']}")

    # --- DOCUMENTO_DESCONHECIDO e aceito em arquivo.tipo_documento? ---
    print(f"\n=== teste: '{TESTE_TIPO}' em arquivo.tipo_documento ===")
    con.execute("SAVEPOINT t")
    try:
        con.execute(
            "INSERT INTO arquivo (chave, tipo_documento) VALUES ('__teste__', ?)",
            (TESTE_TIPO,),
        )
        print("  ACEITO")
    except sqlite3.Error as e:
        print(f"  REJEITADO: {e}")
    finally:
        con.execute("ROLLBACK TO t")
        con.execute("RELEASE t")

    # --- plano de adicao ---
    print("\n=== campos a adicionar ===")
    plano = []
    for tipo, campo, (tipo_mod, campo_mod) in ADICIONAR:
        ja = con.execute(
            "SELECT 1 FROM tipo_campo WHERE tipo_documento = ? AND campo = ?",
            (tipo, campo),
        ).fetchone()
        if ja:
            print(f"  [JA EXISTE] {tipo}.{campo}")
            continue
        modelo = con.execute(
            "SELECT papel, tipo_valor FROM tipo_campo "
            "WHERE tipo_documento = ? AND campo = ?",
            (tipo_mod, campo_mod),
        ).fetchone()
        if not modelo:
            print(
                f"  [SEM MODELO] {tipo}.{campo} — modelo "
                f"{tipo_mod}.{campo_mod} nao encontrado"
            )
            continue
        print(
            f"  [ADICIONAR] {tipo}.{campo}  "
            f"papel={modelo['papel']}  tipo_valor={modelo['tipo_valor']}"
            f"  (espelha {tipo_mod}.{campo_mod})"
        )
        plano.append((tipo, campo, modelo["papel"], modelo["tipo_valor"]))

    if not plano:
        print("\nNada a fazer.")
        con.close()
        return

    if not args.executar:
        print(f"\nSimulacao: {len(plano)} linha(s) seriam inseridas.")
        print("Para gravar: python corrigir_tipo_campo.py --executar")
        con.close()
        return

    for tipo, campo, papel, tipo_valor in plano:
        con.execute(
            "INSERT INTO tipo_campo (tipo_documento, campo, papel, tipo_valor) "
            "VALUES (?, ?, ?, ?)",
            (tipo, campo, papel, tipo_valor),
        )
    con.commit()

    total = con.execute("SELECT COUNT(*) FROM tipo_campo").fetchone()[0]
    bloqueio = con.execute(
        "SELECT COUNT(*) FROM tipo_campo WHERE papel = 'BLOQUEIO'"
    ).fetchone()[0]
    print(f"\n{len(plano)} linha(s) inseridas.")
    print(f"tipo_campo agora tem {total} regra(s), {bloqueio} de BLOQUEIO.")

    print("\n=== tipo_campo final ===")
    for r in con.execute(
        "SELECT tipo_documento, campo, papel, tipo_valor FROM tipo_campo "
        "ORDER BY tipo_documento, papel DESC, campo"
    ):
        print(
            f"  {r['tipo_documento']:22} {r['campo']:24} "
            f"{r['papel']:10} {r['tipo_valor']}"
        )

    con.close()


if __name__ == "__main__":
    main()
