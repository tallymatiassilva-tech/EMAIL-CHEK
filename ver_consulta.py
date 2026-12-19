"""Encontra a causa real da tela de Consulta quebrada. Somente leitura.

POR QUE ESTE SCRIPT
  main.py nao importa abas_lotes nem reprocessar_lotes (os dois orfaos
  ja foram isolados em _orfaos/). Logo a Consulta quebra por algo dentro
  do proprio main.py ou em quem ele chama.

FAZ CINCO TESTES, DO MAIS DIRETO AO MAIS ESPECIFICO
  1. sintaxe de todos os .py (confirma que os orfaos eram os unicos)
  2. AppTest do Streamlit: executa o app de verdade e devolve a excecao
     com linha, sem precisar de navegador
  3. corpo de _tela_consulta e as funcoes que ela chama
  4. cada funcao de database.py usada por ela existe?
  5. colunas citadas no SQL dessas funcoes existem no banco?

NAO ALTERA NADA. NAO ABRE NAVEGADOR. NAO ESCREVE NO BANCO.
"""
import ast
import re
import sqlite3
import sys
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
total = 0
ruins = []
for p in sorted(Path(".").glob("*.py")):
    total += 1
    try:
        ast.parse(p.read_text(encoding="utf-8-sig"))
    except SyntaxError as e:
        print("  %-28s ERRO linha %s: %s" % (p.name, e.lineno, e.msg))
        ruins.append(p.name)
    except Exception as e:
        print("  %-28s FALHOU %s" % (p.name, type(e).__name__))
        ruins.append(p.name)
print("  %d arquivo(s), %d com problema" % (total, len(ruins)))
if ruins:
    print("  ATENCAO: %s" % ", ".join(ruins))
else:
    print("  sintaxe limpa em todos")

# ================================================================ 2
print()
l("=")
print("2. EXECUCAO REAL PELO APPTEST DO STREAMLIT")
l("=")
try:
    from streamlit.testing.v1 import AppTest
    print("  streamlit.testing disponivel")
except Exception as e:
    AppTest = None
    print("  indisponivel nesta versao: %s" % type(e).__name__)

if AppTest is not None:
    try:
        at = AppTest.from_file("main.py", default_timeout=120)
        at.run()
        excs = list(at.exception)
        if not excs:
            print("  rodou sem excecao na tela inicial")
            print("  -> o erro aparece ao entrar em Consulta, ver secao 3")
            # tentativa de trocar de tela, se houver radio/selectbox
            try:
                opts = []
                for w in list(at.sidebar.radio) + list(at.radio):
                    opts += [str(o) for o in w.options]
                alvo = [o for o in opts if "onsult" in o]
                print("  opcoes de tela: %s" % (opts or "nenhuma"))
                if alvo:
                    for w in list(at.sidebar.radio) + list(at.radio):
                        if any("onsult" in str(o) for o in w.options):
                            w.set_value(alvo[0]).run()
                            break
                    excs2 = list(at.exception)
                    if excs2:
                        print("  AO ENTRAR EM CONSULTA: %d excecao(oes)" % len(excs2))
                        for ex in excs2:
                            print()
                            print("  TIPO : %s" % getattr(ex, "type", "?"))
                            print("  MSG  : %s" % str(getattr(ex, "message", ex))[:300])
                            print("  STACK:")
                            for ln in str(getattr(ex, "stack_trace", "")).splitlines()[-14:]:
                                print("     %s" % ln[:70])
                    else:
                        print("  entrou em Consulta sem excecao")
                        print("  -> se a tela aparece quebrada sem erro, e layout")
            except Exception as e:
                print("  nao foi possivel trocar de tela: %s" % e)
    except Exception as e:
        print("  AppTest falhou ao executar: %s: %s" % (type(e).__name__, e))

# ================================================================ 3
print()
l("=")
print("3. CORPO DE _tela_consulta")
l("=")

mp = Path("main.py")
txt = mp.read_text(encoding="utf-8-sig")
arv = ast.parse(txt)

fn = None
for n in ast.walk(arv):
    if isinstance(n, ast.FunctionDef) and n.name == "_tela_consulta":
        fn = n
        break

if fn is None:
    print("  _tela_consulta NAO EXISTE em main.py")
    print("  As funcoes de tela encontradas sao:")
    for n in ast.walk(arv):
        if isinstance(n, ast.FunctionDef) and n.name.startswith("_tela"):
            print("     %s (linha %d)" % (n.name, n.lineno))
    raise SystemExit(0)

seg = ast.get_source_segment(txt, fn) or ""
print("  linhas %d-%d (%d linhas)" % (fn.lineno, fn.end_lineno,
                                      len(seg.splitlines())))
print()
for ln in seg.splitlines()[:55]:
    print("  | %s" % ln[:72])
if len(seg.splitlines()) > 55:
    print("  | ... (%d linhas a mais)" % (len(seg.splitlines()) - 55))

# ================================================================ 4
print()
l("=")
print("4. FUNCOES CHAMADAS: EXISTEM?")
l("=")

chamadas_db = set()
for sub in ast.walk(fn):
    if isinstance(sub, ast.Call):
        f = sub.func
        if isinstance(f, ast.Attribute):
            base = getattr(f.value, "id", "")
            if base in ("db", "database"):
                chamadas_db.add(f.attr)

dbp = Path("database.py")
db_txt = dbp.read_text(encoding="utf-8-sig")
db_arv = ast.parse(db_txt)
db_fns = {n.name for n in db_arv.body if isinstance(n, ast.FunctionDef)}

print("  chamadas a database.* na tela: %d" % len(chamadas_db))
for nome in sorted(chamadas_db):
    existe = nome in db_fns
    print("     %-34s %s" % (nome, "ok" if existe else "NAO EXISTE <-- erro"))
    if not existe:
        parecidas = [f for f in db_fns if nome.split("_")[0] in f]
        if parecidas:
            print("        parecidas: %s" % ", ".join(sorted(parecidas)[:4]))

locais = {n.name for n in ast.walk(arv) if isinstance(n, ast.FunctionDef)}
faltam = sorted(n for n in chamadas_db if n not in db_fns)
if not faltam:
    print("  todas existem em database.py")

# ================================================================ 5
print()
l("=")
print("5. COLUNAS DO SQL vs BANCO")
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
    print("  banco nao localizado")
else:
    con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        cols = {r[1] for r in con.execute(
            "PRAGMA table_info(reembolsos)").fetchall()}
    finally:
        con.close()
    print("  colunas em reembolsos: %d" % len(cols))

    # colunas citadas no SQL das funcoes usadas pela tela
    usadas = set()
    for n in ast.walk(db_arv):
        if isinstance(n, ast.FunctionDef) and n.name in chamadas_db:
            for sub in ast.walk(n):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    for tok in re.findall(r"\b[a-z][a-z0-9_]{3,}\b", sub.value):
                        usadas.add(tok)

    IGNORAR = {
        "select", "from", "where", "order", "group", "limit", "offset",
        "count", "desc", "asc", "like", "null", "join", "left", "inner",
        "update", "insert", "into", "values", "set", "and", "not", "trim",
        "reembolsos", "status", "coalesce", "sum", "case", "when", "then",
        "else", "end", "distinct", "lower", "upper", "replace", "length",
        "col", "row", "params", "nome", "total",
    }
    suspeitas = sorted(t for t in usadas
                       if t not in cols and t not in IGNORAR
                       and "_" in t)
    print("  colunas citadas no SQL dessas funcoes: %d" % len(usadas))
    if suspeitas:
        print("  citadas que NAO existem no banco:")
        for t in suspeitas[:15]:
            print("     %s" % t)
        print("  -> se alguma for coluna real com nome antigo, a consulta")
        print("     estoura no SELECT e a tela aparece com erro vermelho.")
    else:
        print("  nenhuma coluna citada esta ausente do banco")

# ================================================================ 6
print()
l("=")
print("6. O QUE FAZER")
l("=")
print("  secao 2 com excecao   -> a mensagem e a linha ja apontam o conserto")
print("  secao 4 com NAO EXISTE -> funcao renomeada ou removida de database.py")
print("  secao 5 com coluna ausente -> schema antigo, nao a tela")
print("  nada disso           -> preciso do texto vermelho do Streamlit")
print()
print("fim. nada foi alterado.")
