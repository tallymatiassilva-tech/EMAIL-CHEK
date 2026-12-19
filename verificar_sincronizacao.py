"""Verifica a ligacao da sincronizacao em telas/baixas.py. Somente leitura."""
import ast
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ALVO = Path("telas") / "baixas.py"
MARCA = "# >>> sincroniza apos gravar"

txt = ALVO.read_text(encoding="utf-8-sig")
arvore = ast.parse(txt)


def corpo(nome):
    for n in arvore.body:
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            return n
    return None


g = corpo("gravar")
r = corpo("render")
print("gravar(): %d-%d" % (g.lineno, g.end_lineno))
print("render(): %d-%d" % (r.lineno, r.end_lineno))

# chamada dentro de gravar
chamada = None
for n in ast.walk(g):
    if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "apos_baixa":
        chamada = n
        break
# pop dentro de render
pop = None
for n in ast.walk(r):
    if isinstance(n, ast.Call):
        f = n.func
        if getattr(f, "attr", "") == "pop" or getattr(f, "id", "") == "pop":
            if any(isinstance(a, ast.Constant) and a.value == "_sinc_baixa"
                   for a in n.args):
                pop = n
                break

print()
if chamada:
    print("apos_baixa() na linha %d, dentro de gravar(): OK" % chamada.lineno)
    print("  argumentos: %d" % len(chamada.args))
else:
    print("apos_baixa() NAO encontrada dentro de gravar(): FALHOU")

if pop:
    print("pop('_sinc_baixa') na linha %d, dentro de render(): OK" % pop.lineno)
else:
    print("pop('_sinc_baixa') NAO encontrado dentro de render(): FALHOU")

# st no escopo do modulo?
tem_st = any(
    isinstance(n, ast.Import) and any(a.name == "streamlit" for a in n.names)
    for n in arvore.body
)
print("streamlit importado no modulo: %s" % ("SIM" if tem_st else "NAO"))

# ordem: chamada DEPOIS do commit?
commits = [n.lineno for n in ast.walk(g) if isinstance(n, ast.Call)
           and getattr(n.func, "attr", "") == "commit"]
print()
print("con.commit() em: %s" % (commits or "nao achado"))
if chamada and commits:
    ok = chamada.lineno > max(commits)
    print("apos_baixa() vem DEPOIS do commit: %s" % ("OK" if ok else "FALHOU"))

# trechos crus, com indentacao
linhas = txt.splitlines()
print()
print("=" * 70)
print("TRECHO EM gravar() (indentacao preservada)")
print("=" * 70)
for k in range(max(0, chamada.lineno - 6), min(len(linhas), chamada.lineno + 6)):
    print("%4d |%s" % (k + 1, linhas[k][:88]))
print()
print("=" * 70)
print("TRECHO EM render()")
print("=" * 70)
for k in range(max(0, pop.lineno - 2), min(len(linhas), pop.lineno + 14)):
    print("%4d |%s" % (k + 1, linhas[k][:88]))
