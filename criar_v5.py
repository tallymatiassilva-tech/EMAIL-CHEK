# criar_v5.py — cria reembolsos_v5.db a partir de schema_v5.sql
# Nao toca em data/reembolsos.db nem em nenhum banco existente.
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SCHEMA = RAIZ / "schema_v5.sql"
DESTINO = RAIZ / "reembolsos_v5.db"

# tabelas e views que o schema_v5.sql deve criar
TABELAS = [
    "schema_info",
    "arquivo",
    "arquivo_caminho",
    "arquivo_campo",
    "tipo_campo",
    "remessa",
    "comprovante",
    "comprovante_remessa",
    "backup_log",
]
VIEWS = [
    "v_arquivo_bloqueio",
    "v_arquivo_estado",
    "v_recebido",
    "v_comprovante_divergente",
    "v_remessa_estado",
    "v_painel",
]


def main():
    if not SCHEMA.exists():
        sys.exit(f"ERRO: {SCHEMA.name} nao encontrado em {RAIZ}")

    if DESTINO.exists():
        sys.exit(
            f"ERRO: {DESTINO.name} ja existe.\n"
            "Renomeie ou apague antes de rodar de novo."
        )

    con = sqlite3.connect(DESTINO)
    try:
        con.executescript(SCHEMA.read_text(encoding="utf-8-sig"))
        con.commit()
    except sqlite3.Error as e:
        con.close()
        DESTINO.unlink(missing_ok=True)
        sys.exit(f"ERRO ao executar o schema: {e}")

    print(f"Banco criado: {DESTINO}\n")

    # --- conferencia de estrutura ---
    objetos = dict(
        con.execute(
            "SELECT name, type FROM sqlite_master "
            "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    )

    print("=== TABELAS ===")
    for t in TABELAS:
        marca = "OK  " if objetos.get(t) == "table" else "FALTA"
        print(f"  [{marca}] {t}")

    print("\n=== VIEWS ===")
    for v in VIEWS:
        marca = "OK  " if objetos.get(v) == "view" else "FALTA"
        print(f"  [{marca}] {v}")

    faltando = [n for n in TABELAS + VIEWS if n not in objetos]
    extras = sorted(set(objetos) - set(TABELAS + VIEWS))
    if extras:
        print(f"\nExtras encontrados: {', '.join(extras)}")

    # --- conferencia de conteudo ---
    print("\n=== CONTEUDO ===")
    try:
        versao = con.execute("SELECT versao FROM schema_info").fetchone()
        print(f"  schema_info.versao = {versao[0] if versao else '(vazio)'}")
    except sqlite3.Error as e:
        print(f"  schema_info: ERRO {e}")

    try:
        regras = con.execute("SELECT COUNT(*) FROM tipo_campo").fetchone()[0]
        print(f"  tipo_campo: {regras} regras (esperado 14)")
        bloqueio = con.execute(
            "SELECT COUNT(*) FROM tipo_campo WHERE papel = 'BLOQUEIO'"
        ).fetchone()[0]
        print(f"  campos de BLOQUEIO: {bloqueio} (esperado 6)")
    except sqlite3.Error as e:
        print(f"  tipo_campo: ERRO {e}")

    # --- conferencia das views ---
    print("\n=== VIEWS EXECUTANDO ===")
    for v, sql in [
        ("v_arquivo_estado", "SELECT COUNT(*) FROM v_arquivo_estado"),
        ("v_recebido", "SELECT COUNT(*) FROM v_recebido"),
        ("v_comprovante_divergente", "SELECT COUNT(*) FROM v_comprovante_divergente"),
        ("v_remessa_estado", "SELECT COUNT(*) FROM v_remessa_estado"),
        ("v_painel", "SELECT COUNT(*) FROM v_painel"),
    ]:
        try:
            n = con.execute(sql).fetchone()[0]
            print(f"  [OK  ] {v} -> {n} linha(s)")
        except sqlite3.Error as e:
            # v_arquivo_bloqueio depende de v_arquivo_estado; checa separado
            print(f"  [ERRO] {v} -> {e}")

    try:
        n = con.execute("SELECT COUNT(*) FROM v_arquivo_bloqueio").fetchone()[0]
        print(f"  [OK  ] v_arquivo_bloqueio -> {n} linha(s)")
    except sqlite3.Error as e:
        print(f"  [ERRO] v_arquivo_bloqueio -> {e}")

    # --- chave de integridade ---
    print("\n=== INTEGRIDADE ===")
    print(f"  foreign_keys = {con.execute('PRAGMA foreign_keys').fetchone()[0]}")
    print(f"  journal_mode = {con.execute('PRAGMA journal_mode').fetchone()[0]}")
    ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    print(f"  integrity_check = {ok}")

    con.close()

    print()
    if faltando:
        print(f"ATENCAO: {len(faltando)} objeto(s) nao foram criados: {faltando}")
    else:
        print(f"SUCESSO: {len(TABELAS)} tabelas e {len(VIEWS)} views criadas.")
        print("O banco de trabalho (data/reembolsos.db) NAO foi alterado.")


if __name__ == "__main__":
    main()
