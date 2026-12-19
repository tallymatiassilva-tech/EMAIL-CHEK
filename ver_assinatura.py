"""Mostra a assinatura real de processar_pasta_raiz e quem a chama.

POR QUE
  Select-String mostrou so "def processar_pasta_raiz(" — a assinatura
  ocupa varias linhas. E preciso ver os parametros reais para saber se
  aceita remessas= e apenas_novas=.

NAO ALTERA NADA.
"""
import ast
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def l(c="-", n=68):
    print(c * n)


P = Path("pipeline.py")
txt = P.read_text(encoding="utf-8-sig")
linhas = txt.splitlines()
arv = ast.parse(txt)

print()
l("=")
print("1. ASSINATURA REAL")
l("=")

fn = None
for n in ast.walk(arv):
    if isinstance(n, ast.FunctionDef) and n.name == "processar_pasta_raiz":
        fn = n
        break

if fn is None:
    print("  nao existe em pipeline.py")
    raise SystemExit(1)

for k in range(fn.lineno, min(fn.lineno + 8, len(linhas) + 1)):
    print("  %4d | %s" % (k, linhas[k - 1][:64]))

a = fn.args
todos = list(getattr(a, "posonlyargs", [])) + list(a.args)
defaults = [None] * (len(todos) - len(a.defaults)) + list(a.defaults)
nomes = [x.arg for x in todos]

print()
print("  parametros:")
for arg, d in zip(todos, defaults):
    print("     %-14s %s" % (arg.arg,
                             "(tem padrao)" if d is not None else "(OBRIGATORIO)"))

print()
print("  aceita remessas=     : %s" % ("SIM" if "remessas" in nomes else "NAO"))
print("  aceita apenas_novas= : %s" % ("SIM" if "apenas_novas" in nomes else "NAO"))

print()
l("=")
print("2. QUEM CHAMA")
l("=")

achou = 0
for py in sorted(Path(".").glob("*.py")):
    if py.name == "ver_assinatura.py":
        continue
    try:
        t = py.read_text(encoding="utf-8-sig")
    except Exception:
        continue
    if "processar_pasta_raiz" not in t:
        continue
    ls = t.splitlines()
    for i, ln in enumerate(ls, 1):
        if "processar_pasta_raiz" in ln and "def " not in ln:
            print()
            print("  %s:%d" % (py.name, i))
            for k in range(i, min(i + 5, len(ls) + 1)):
                print("     %4d | %s" % (k, ls[k - 1].strip()[:58]))
            achou += 1

if not achou:
    print("  nenhuma chamada encontrada nos .py da raiz")

print()
l("=")
print("3. LEITURA")
l("=")
print("  assinatura com remessas= e apenas_novas= -> v4 instalada, ok")
print("  assinatura so com raiz                  -> v2/v3 instalada")
print("  ai a chamada com remessas= estoura com 'argumento de palavra-")
print("  chave inesperado', e a funcao precisa ser trocada pela v4.")
print()
print("fim. nada foi alterado.")
