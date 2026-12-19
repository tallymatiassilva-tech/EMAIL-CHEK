"""Migracao: baixa + trilha de tudo que e gravado.

ADICIONA
  reembolsos.baixa_em          data da baixa, AAAA-MM-DD
  reembolsos.baixa_protocolo   numero do lancamento no sistema
  reembolsos.baixa_obs         observacao livre
  tabela eventos               trilha de INSERT, UPDATE e DELETE
  triggers trg_reembolsos_*    escrevem na trilha automaticamente
  view vw_reembolsos           reembolsos + coluna baixa (SIM/NAO)

POR QUE TRIGGERS
  Qualquer gravacao entra na trilha: pipeline, tela, console, script,
  DB Browser. Nao depende de lembrar de chamar funcao em cada lugar.

SEGURANCA
  Copia o .db antes dos ALTER. Nao remove nada. Idempotente: rodar
  duas vezes nao duplica coluna nem trigger.

USO
  python migrar_baixa.py                      # mostra o plano
  python migrar_baixa.py --aplicar            # executa
  python migrar_baixa.py --aplicar --db x.db  # banco especifico
"""
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv


def arg(nome):
    if nome in sys.argv:
        i = sys.argv.index(nome)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def acha_db():
    escolhido = arg("--db")
    if escolhido:
        p = Path(escolhido)
        if not p.is_file():
            sys.exit("banco nao encontrado: %s" % p)
        return p
    try:
        import database as db
        for n in ("DB_PATH", "CAMINHO_DB", "db_path", "caminho_db", "ARQUIVO"):
            v = getattr(db, n, None)
            if isinstance(v, (str, Path)) and str(v).strip():
                p = Path(str(v))
                if p.is_file():
                    return p
    except Exception:
        pass
    for padrao in ("*.db", "*.sqlite", "*.sqlite3"):
        achados = sorted(Path(".").glob(padrao),
                         key=lambda p: p.stat().st_size, reverse=True)
        if achados:
            return achados[0]
    sys.exit("banco nao encontrado; use --db caminho.db")


NOVAS = [("baixa_em", "TEXT"),
         ("baixa_protocolo", "TEXT"),
         ("baixa_obs", "TEXT")]

EVENTOS = """
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quando TEXT NOT NULL,
  tabela TEXT NOT NULL,
  operacao TEXT NOT NULL,
  remessa TEXT,
  campo TEXT,
  valor_antigo TEXT,
  valor_novo TEXT
)"""

INDICES = [
    "CREATE INDEX IF NOT EXISTS ix_eventos_remessa ON eventos(remessa)",
    "CREATE INDEX IF NOT EXISTS ix_eventos_quando ON eventos(quando)",
]

VIEW = """
CREATE VIEW vw_reembolsos AS
SELECT r.*,
       CASE WHEN r.baixa_em IS NULL OR TRIM(r.baixa_em) = ''
            THEN 'NAO' ELSE 'SIM' END AS baixa
FROM reembolsos AS r"""


def _ins(prefixo, idcol, operacao, campo, velho, novo):
    return (
        "INSERT INTO eventos(quando, tabela, operacao, remessa, campo, "
        "valor_antigo, valor_novo)\n"
        "  VALUES (datetime('now','localtime'), 'reembolsos', '%s', "
        "%s.\"%s\", %s, %s, %s);"
        % (operacao, prefixo, idcol, campo, velho, novo)
    )


def sql_trilha(colunas):
    idcol = "numero_remessa" if "numero_remessa" in colunas else colunas[0]
    stmts = [
        "DROP TRIGGER IF EXISTS trg_reembolsos_ins",
        "DROP TRIGGER IF EXISTS trg_reembolsos_upd",
        "DROP TRIGGER IF EXISTS trg_reembolsos_del",
        "CREATE TRIGGER trg_reembolsos_ins AFTER INSERT ON reembolsos\n"
        "BEGIN\n  " + _ins("NEW", idcol, "INSERT", "NULL", "NULL", "NULL")
        + "\nEND",
        "CREATE TRIGGER trg_reembolsos_del AFTER DELETE ON reembolsos\n"
        "BEGIN\n  " + _ins("OLD", idcol, "DELETE", "NULL", "'removido'", "NULL")
        + "\nEND",
    ]
    linhas = []
    for c in colunas:
        if c == idcol:
            continue
        linhas.append(
            "  INSERT INTO eventos(quando, tabela, operacao, remessa, campo, "
            "valor_antigo, valor_novo)\n"
            "  SELECT datetime('now','localtime'), 'reembolsos', 'UPDATE', "
            "NEW.\"%s\", '%s',\n"
            "         CAST(OLD.\"%s\" AS TEXT), CAST(NEW.\"%s\" AS TEXT)\n"
            "  WHERE (OLD.\"%s\" IS NULL) <> (NEW.\"%s\" IS NULL)\n"
            "     OR OLD.\"%s\" <> NEW.\"%s\";"
            % (idcol, c, c, c, c, c, c, c)
        )
    stmts.append("CREATE TRIGGER trg_reembolsos_upd AFTER UPDATE ON reembolsos\n"
                 "BEGIN\n" + "\n".join(linhas) + "\nEND")
    return stmts


DB = acha_db()
con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
cur = con.cursor()

print("=" * 74)
print("BANCO: %s  (%.2f MB)" % (DB, DB.stat().st_size / 1048576))
print("=" * 74)

cols = [r[1] for r in cur.execute("PRAGMA table_info(reembolsos)").fetchall()]
if not cols:
    con.close()
    sys.exit("tabela reembolsos nao existe neste banco")

print()
print("COLUNAS ATUAIS (%d)" % len(cols))
print("  " + ", ".join(cols))

print()
print("A ADICIONAR")
for nome, tipo in NOVAS:
    print("  %-18s %s" % (nome, "ja existe" if nome in cols else "+ " + tipo))

print()
print("TABELAS")
print("  " + ", ".join(
    r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")))

trilha = sql_trilha(cols)
print()
print("TRIGGERS QUE SERAO CRIADOS: %d comandos" % len(trilha))
print("  trg_reembolsos_ins   AFTER INSERT")
print("  trg_reembolsos_upd   AFTER UPDATE  (%d campos vigiados)" % (len(cols) - 1))
print("  trg_reembolsos_del   AFTER DELETE")
print()
print("  exemplo do que a trilha grava em uma correcao de valor:")
print("    quando=2026-12-14 22:30:11 | operacao=UPDATE")
print("    remessa=18106900545290 | campo=valor_reembolso_cliente")
print("    valor_antigo=28.47 | valor_novo=31.90")

if not APLICAR:
    print()
    print("=" * 74)
    print("PLANO. Nada gravado. Para executar:")
    print("  python migrar_baixa.py --aplicar")
    print("=" * 74)
    con.close()
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = DB.with_suffix(DB.suffix + ".bak_%s" % stamp)
shutil.copy2(DB, bak)
print()
print("backup: %s" % bak.name)

adicionadas = []
for nome, tipo in NOVAS:
    if nome not in cols:
        cur.execute('ALTER TABLE reembolsos ADD COLUMN "%s" %s' % (nome, tipo))
        adicionadas.append(nome)

cur.execute(EVENTOS)
for s in INDICES:
    cur.execute(s)
for s in trilha:
    cur.execute(s)
cur.execute("DROP VIEW IF EXISTS vw_reembolsos")
cur.execute(VIEW)
con.commit()

print("colunas adicionadas: %s" % (", ".join(adicionadas) or "nenhuma (ja existiam)"))

print()
print("=" * 74)
print("CONFERENCIA")
print("=" * 74)
print("  triggers: %s" % ", ".join(
    r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger' "
        "AND name LIKE 'trg_reembolsos%' ORDER BY name")))
print("  eventos registrados ate agora: %d"
      % cur.execute("SELECT COUNT(*) FROM eventos").fetchone()[0])
print("  view vw_reembolsos: %s" % ("ok" if cur.execute(
    "SELECT COUNT(*) FROM sqlite_master WHERE type='view' "
    "AND name='vw_reembolsos'").fetchone()[0] else "NAO"))

teste = cur.execute("SELECT * FROM vw_reembolsos LIMIT 1").fetchone()
if teste:
    d = dict(teste)
    print("  coluna baixa na view: %r" % d.get("baixa"))

con.close()
print()
print("Pronto. Agora crie registro.py e rode instalar_painel.py.")
