"""backup_aprendizado.py — protege o aprendizado do app.

Nao altera nenhum arquivo do motor. Le o banco do app (DB_PATH) e grava
duas copias em backups/: o .db completo e um .json legivel, que sobrevive
mesmo se o banco for corrompido ou perdido.

Uso:
    python backup_aprendizado.py                  -> backup + status
    python backup_aprendizado.py --status         -> so o status
    python backup_aprendizado.py --restaurar ARQ  -> restaura do .json
"""
import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from config import DB_PATH

RAIZ = Path(__file__).resolve().parent
BACKUPS = RAIZ / "backups"
TABELAS = ("layout_treinado", "fila_treinamento")


def conectar(caminho=None):
    con = sqlite3.connect(caminho or Path(DB_PATH), timeout=30)
    con.row_factory = sqlite3.Row
    return con


def existe(con, tabela):
    sql = "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?"
    return con.execute(sql, (tabela,)).fetchone() is not None


def linhas(con, tabela):
    if not existe(con, tabela):
        return []
    return [dict(r) for r in con.execute('SELECT * FROM "%s"' % tabela)]


def status():
    p = Path(DB_PATH)
    print("Banco do app:", p.resolve())
    if not p.is_file():
        print("  NAO EXISTE — o aprendizado ja foi perdido.")
        return
    print("Tamanho     : %s bytes\n" % format(p.stat().st_size, ","))

    con = conectar()
    try:
        for t in TABELAS:
            print("  %-20s %4d linha(s)" % (t, len(linhas(con, t))))

        layouts = linhas(con, "layout_treinado")
        if not layouts:
            print("\n  (nenhum layout aprendido ainda)")
            return

        taxas = [l.get("taxa_acerto") or 0 for l in layouts]
        print("\n  taxa media  : %.1f%%" % (sum(taxas) / len(taxas)))

        por_tipo = {}
        for l in layouts:
            tipo = l.get("tipo_documento") or "(sem tipo)"
            por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
        print("  por tipo    :")
        for tipo, n in sorted(por_tipo.items(), key=lambda x: -x[1]):
            print("    %-28s %d" % (tipo, n))

        usos = [l.get("ultima_utilizacao") or "" for l in layouts]
        usos = [u for u in usos if u]
        if usos:
            print("  uso mais recente: %s" % max(usos))
    finally:
        con.close()


def backup():
    origem = Path(DB_PATH)
    if not origem.is_file():
        raise SystemExit("Banco nao encontrado: %s\nNada a copiar." % origem)

    BACKUPS.mkdir(exist_ok=True)
    agora = datetime.now()
    marca = agora.strftime("%Y%m%d_%H%M%S")

    destino_db = BACKUPS / ("reembolsos_%s.db" % marca)
    con = conectar()
    try:
        copia = sqlite3.connect(destino_db)
        con.backup(copia)
        copia.close()
        dados = dict((t, linhas(con, t)) for t in TABELAS)
    finally:
        con.close()

    destino_json = BACKUPS / ("aprendizado_%s.json" % marca)
    destino_json.write_text(
        json.dumps(
            {
                "gerado_em": agora.isoformat(timespec="seconds"),
                "banco_origem": str(origem.resolve()),
                "tabelas": dados,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("Backup concluido:")
    print("  %s  (%s bytes)" % (destino_db.name, format(destino_db.stat().st_size, ",")))
    print("  %s" % destino_json.name)
    for t, regs in dados.items():
        print("    %s: %d linha(s)" % (t, len(regs)))
    return destino_json


def restaurar(arquivo):
    arq = Path(arquivo)
    if not arq.is_file():
        raise SystemExit("Arquivo nao encontrado: %s" % arq)

    pacote = json.loads(arq.read_text(encoding="utf-8"))
    tabelas = pacote.get("tabelas") or {}
    print("Restaurando de %s (gerado em %s)\n" % (arq.name, pacote.get("gerado_em")))

    con = conectar()
    gravados = {}
    try:
        for tabela, regs in tabelas.items():
            if not existe(con, tabela):
                print("  aviso: tabela %s nao existe — rode init_db() antes" % tabela)
                continue
            cols = set(r[1] for r in con.execute('PRAGMA table_info("%s")' % tabela))
            n = 0
            for reg in regs:
                usar = dict((k, v) for k, v in reg.items() if k in cols)
                if not usar:
                    continue
                campos = list(usar.keys())
                if tabela == "layout_treinado":
                    achado = con.execute(
                        "SELECT id FROM layout_treinado "
                        "WHERE tipo_documento=? AND hash_layout=?",
                        (reg.get("tipo_documento"), reg.get("hash_layout")),
                    ).fetchone()
                    if achado:
                        sets = ",".join("%s=?" % c for c in campos if c != "id")
                        vals = [v for k, v in usar.items() if k != "id"]
                        con.execute(
                            "UPDATE layout_treinado SET %s WHERE id=?" % sets,
                            vals + [achado["id"]],
                        )
                    else:
                        con.execute(
                            "INSERT INTO layout_treinado (%s) VALUES (%s)"
                            % (",".join(campos), ",".join("?" * len(campos))),
                            list(usar.values()),
                        )
                else:
                    con.execute(
                        'INSERT OR IGNORE INTO "%s" (%s) VALUES (%s)'
                        % (tabela, ",".join(campos), ",".join("?" * len(campos))),
                        list(usar.values()),
                    )
                n += 1
            gravados[tabela] = n
        con.commit()
    finally:
        con.close()

    print("Restaurado:")
    for t, n in gravados.items():
        print("  %s: %d linha(s)" % (t, n))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--restaurar", metavar="ARQ")
    args = ap.parse_args()

    if args.restaurar:
        restaurar(args.restaurar)
    elif args.status:
        status()
    else:
        backup()
        print()
        status()


if __name__ == "__main__":
    main()
