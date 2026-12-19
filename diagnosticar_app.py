"""Diagnostico do app Streamlit. Somente leitura, nao altera nada.

CHECA
  1. sintaxe de cada arquivo do nucleo
  2. nomes usados antes de serem definidos (o caso do NameError)
  3. modulos locais que nao existem (import quebrado)
  4. estado de TELAS e ROTAS no main.py

NAO EXECUTA o app, entao nao depende de banco nem de streamlit.
"""
import ast
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

NUCLEO = ["main.py", "app.py", "config.py", "database.py", "pipeline.py",
          "utils.py", "visualizador.py", "registro.py", "ao_vivo.py",
          "planilha_drive.py", "criar_tela.py", "persistence.py",
          "log_manager.py"]


def linha(c="="):
    print(c * 74)


def cargas(expr):
    """Nomes lidos dentro de uma expressao."""
    nomes = set()
    for n in ast.walk(expr):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            nomes.add(n.id)
    return nomes


def base_builtins():
    import builtins
    return set(dir(builtins))


def checar(caminho):
    """Devolve (erros_sintaxe, ordem_quebrada, imports_faltando)."""
    src = caminho.read_text(encoding="utf-8-sig")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return (["linha %s: %s" % (e.lineno, e.msg)], [], [])

    definidos = base_builtins()
    ordem = []
    faltando = []

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            definidos.add(node.name)
            continue
        if isinstance(node, ast.Import):
            for a in node.names:
                definidos.add((a.asname or a.name).split(".")[0])
            continue
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level == 0 and mod.split(".")[0] not in ("", "__future__"):
                raiz = mod.split(".")[0]
                if not (Path(raiz + ".py").is_file()
                        or (Path(raiz) / "__init__.py").is_file()):
                    faltando.append("linha %d: modulo %r nao existe aqui"
                                    % (node.lineno, raiz))
            for a in node.names:
                definidos.add(a.asname or a.name)
            continue
        if isinstance(node, ast.Assign):
            for n in sorted(cargas(node.value)):
                if n not in definidos:
                    ordem.append("linha %d: usa %r antes de definir"
                                 % (node.lineno, n))
            for t in node.targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        definidos.add(n.id)
            continue
        if isinstance(node, ast.Expr):
            for n in sorted(cargas(node.value)):
                if n not in definidos:
                    ordem.append("linha %d: usa %r antes de definir"
                                 % (node.lineno, n))
    return ([], ordem, faltando)


print()
linha()
print("1. ARQUIVOS DO NUCLEO")
linha()
for nome in NUCLEO:
    p = Path(nome)
    if not p.is_file():
        print("  %-20s ausente" % nome)
        continue
    st = p.stat()
    import datetime as dt
    print("  %-20s %7d bytes   %s" % (
        nome, st.st_size,
        dt.datetime.fromtimestamp(st.st_mtime).strftime("%d/%m %H:%M:%S")))

problemas = 0
for nome in NUCLEO:
    p = Path(nome)
    if not p.is_file():
        continue
    sintaxe, ordem, faltando = checar(p)
    total = len(sintaxe) + len(ordem) + len(faltando)
    if not total:
        continue
    problemas += total
    print()
    linha("-")
    print("2. PROBLEMAS EM %s" % nome)
    linha("-")
    for titulo, itens in (("SINTAXE", sintaxe),
                          ("ORDEM DE DEFINICAO", ordem),
                          ("IMPORT QUEBRADO", faltando)):
        if not itens:
            continue
        print("  %s:" % titulo)
        for i in itens[:12]:
            print("    %s" % i)
        if len(itens) > 12:
            print("    ... e mais %d" % (len(itens) - 12))

print()
linha("-")
print("3. TELAS E ROTAS")
linha("-")
m = Path("main.py")
if m.is_file():
    txt = m.read_text(encoding="utf-8-sig")
    for nome in ("TELAS", "ROTAS"):
        ini = next((k for k, l in enumerate(txt.splitlines())
                    if l.startswith(nome + " ")), None)
        if ini is None:
            print("  %s: nao encontrado" % nome)
            continue
        print("  %s na linha %d:" % (nome, ini + 1))
        print("    %s" % txt.splitlines()[ini].strip()[:100])
    pos_f = next((k for k, l in enumerate(txt.splitlines())
                  if l.startswith("def _tela_baixas(")), None)
    pos_r = next((k for k, l in enumerate(txt.splitlines())
                  if l.startswith("ROTAS ")), None)
    print()
    if pos_f is None:
        print("  _tela_baixas: nao definida")
    elif pos_r is not None and pos_f > pos_r:
        print("  _tela_baixas linha %d, DEPOIS de ROTAS linha %d  <-- NameError"
              % (pos_f + 1, pos_r + 1))
    else:
        print("  _tela_baixas linha %d, antes de ROTAS. Ordem ok."
              % (pos_f + 1))

print()
linha()
print("RESUMO")
linha()
print("  problemas encontrados: %d" % problemas)
print("  pasta telas/: %s" % (
    ", ".join(sorted(x.name for x in Path("telas").iterdir()))
    if Path("telas").is_dir() else "ausente"))
print()
print("fim. nada foi alterado.")
