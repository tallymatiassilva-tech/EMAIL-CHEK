"""Diagnostica a tela de Consulta. Somente leitura.

COBRE AS TRES CAUSAS PROVAVEIS
  1. erro de sintaxe em algum .py (patch aplicado em ponto errado)
  2. arquivo restaurado de backup antigo (a "tela antiga" que voltou)
  3. funcao de consulta quebrada ou sem dados no banco

NAO ABRE NAVEGADOR. NAO ALTERA NADA.
"""
import ast
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def l(c="-", n=72):
    print(c * n)


# ================================================================ 1
print()
l("=")
print("1. SINTAXE DE TODOS OS .py")
l("=")
ruins = []
for p in sorted(Path(".").glob("*.py")):
    try:
        ast.parse(p.read_text(encoding="utf-8-sig"))
    except SyntaxError as e:
        print("  %-30s ERRO linha %s: %s" % (p.name, e.lineno, e.msg))
        ruins.append(p.name)
    except Exception as e:
        print("  %-30s FALHOU %s" % (p.name, type(e).__name__))
        ruins.append(p.name)
print("  %d arquivo(s) .py, %d com problema" % (
    len(list(Path('.').glob('*.py'))), len(ruins)))
if ruins:
    print()
    print("  ATENCAO: %s" % ", ".join(ruins))
    print("  Um patch aplicado no ponto errado deixa o arquivo assim.")
    print("  Reverta pelo .bak mais recente desse arquivo.")

# ================================================================ 2
print()
l("=")
print("2. ARQUIVOS ALTERADOS NOS ULTIMOS DIAS")
l("=")
hoje = datetime.now()
itens = []
for p in Path(".").iterdir():
    if not p.is_file():
        continue
    if p.suffix.lower() not in (".py",) and ".bak" not in p.name:
        continue
    if p.name.startswith("diagnostico"):
        continue
    try:
        itens.append((p.stat().st_mtime, p.name))
    except OSError:
        pass
itens.sort(reverse=True)

print("  20 mais recentes:")
for ts, nome in itens[:20]:
    dt = datetime.fromtimestamp(ts)
    idade = (hoje - dt).total_seconds() / 3600
    marca = ""
    if ".bak" not in nome and idade < 24:
        marca = "  <-- codigo ativo, mexido hoje"
    if ".bak" in nome and idade < 24:
        marca = "  <-- backup de hoje"
    print("  %s  %-42s%s" % (dt.strftime("%d/%m %H:%M"), nome[:42], marca))

print()
print("  Se main.py ou tela_consulta.py aparecerem com horario ANTERIOR ao")
print("  de um .bak, alguem restaurou a versao velha: e a 'tela antiga'.")

# ================================================================ 3
print()
l("=")
print("3. FUNCOES DE CONSULTA")
l("=")
candidatos = ("main.py", "tela_consulta.py", "tela_revisar.py",
              "consulta.py", "database.py")
for nome in candidatos:
    p = Path(nome)
    if not p.is_file():
        print("  %-22s ausente" % nome)
        continue
    try:
        arv = ast.parse(p.read_text(encoding="utf-8-sig"))
    except SyntaxError as e:
        print("  %-22s SINTAXE INVALIDA (linha %s) <-- CAUSA PROVAVEL"
              % (nome, e.lineno))
        continue
    fns = [n.name for n in arv.body if isinstance(n, ast.FunctionDef)]
    alvo = [f for f in fns if any(k in f.lower()
                                  for k in ("consult", "buscar", "listar",
                                            "pesquis", "filtr"))]
    print("  %-22s %d funcao(oes)" % (nome, len(fns)))
    for f in alvo[:12]:
        print("       - %s" % f)

# ================================================================ 4
print()
l("=")
print("4. BANCO DE DADOS")
l("=")
DB = None
try:
    import config
    v = getattr(config, "DB_PATH", None)
    if v and Path(str(v)).is_file():
        DB = Path(str(v))
except Exception as e:
    print("  config: %s" % e)

if DB is None:
    print("  banco nao localizado pelo config")
else:
    print("  %s" % DB)
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        integ = con.execute("PRAGMA integrity_check").fetchone()[0]
        print("  integridade : %s" % integ)
        n = con.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]
        print("  reembolsos  : %d" % n)
        cols = [r[1] for r in con.execute(
            "PRAGMA table_info(reembolsos)").fetchall()]
        print("  colunas     : %d" % len(cols))
        print("  tem status  : %s" % ("status" in cols))
        if "status" in cols:
            for st, q in con.execute(
                    "SELECT status, COUNT(*) FROM reembolsos "
                    "GROUP BY status ORDER BY 2 DESC LIMIT 8"):
                print("     %-22s %d" % (st, q))
    except Exception as e:
        print("  ERRO na consulta: %s: %s" % (type(e).__name__, e))
    finally:
        con.close()

print()
l("=")
print("5. O QUE FAZER COM O RESULTADO")
l("=")
print("  secao 1 com erro      -> reverta o .bak daquele arquivo")
print("  secao 2 com codigo mais velho que o .bak -> restauraram a versao antiga")
print("  secao 4 com erro SQL  -> schema mudou, nao a tela")
print()
print("  Se nada disso apontar, preciso do texto do erro que aparece na tela.")
print("  Copie a mensagem em vermelho do Streamlit, ou o traceback do terminal.")
print()
print("fim. nada foi alterado.")
