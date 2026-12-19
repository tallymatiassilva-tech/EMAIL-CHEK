"""Levanta tudo que a classificacao como pagamento agrupado precisa.

LE
  1. config.Status        -> quais valores existem de verdade
  2. config.STATUS_EM_REVISAO -> o que aparece na tela de Pendencias
  3. main._tela_pendencias    -> como as acoes sao desenhadas hoje
  4. resolver_revisao.py      -> actions e mapa de transicao existentes
  5. ocorrencias de AGRUPADO e campos_manuais nos modulos do nucleo

NAO EXECUTA NADA. Nao abre banco, nao importa streamlit.
"""
import ast
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def linha(c="="):
    print(c * 74)


def fonte(txt, nome, arq):
    try:
        arvore = ast.parse(txt)
    except SyntaxError as e:
        return "  %s: ERRO de sintaxe linha %s: %s" % (arq, e.lineno, e.msg)
    for n in ast.walk(arvore):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == nome:
            seg = ast.get_source_segment(txt, n) or ""
            return "  %s  linhas %d-%d\n%s" % (
                arq, n.lineno, n.end_lineno,
                "\n".join("  | " + l for l in seg.splitlines()))
    return "  %s: def %s nao encontrada" % (arq, nome)


def decl(txt, nome, arq, chave_assign=None):
    try:
        arvore = ast.parse(txt)
    except SyntaxError as e:
        return "  sintaxe: linha %s: %s" % (e.lineno, e.msg)
    for n in arvore.body:
        if isinstance(n, ast.ClassDef) and n.name == nome:
            seg = ast.get_source_segment(txt, n) or ""
            return "\n".join("  | " + l for l in seg.splitlines())
        if chave_assign and isinstance(n, ast.Assign):
            if any(getattr(t, "id", "") == chave_assign for t in n.targets):
                seg = ast.get_source_segment(txt, n) or ""
                return "\n".join("  | " + l for l in seg.splitlines())
    return "  %r nao encontrado em %s" % (nome if not chave_assign else chave_assign, arq)


cfg = Path("config.py")
print()
linha()
print("1. config.py | class Status")
linha()
txt_cfg = cfg.read_text(encoding="utf-8-sig") if cfg.is_file() else ""
print(decl(txt_cfg, "Status", "config.py"))

print()
linha()
print("2. config.py | STATUS_EM_REVISAO")
linha()
print(decl(txt_cfg, "", "config.py", chave_assign="STATUS_EM_REVISAO"))

print()
linha()
print("3. config.py | NOMES/valores ligados a agrupado")
linha()
for k, l in enumerate(txt_cfg.splitlines(), 1):
    if re.search(r"agrup|AGRUP", l, re.I):
        print("  %4d | %s" % (k, l.strip()[:92]))

print()
linha()
print("4. main.py | _tela_pendencias")
linha()
m = Path("main.py")
txt_m = m.read_text(encoding="utf-8-sig") if m.is_file() else ""
print(fonte(txt_m, "_tela_pendencias", "main.py"))

print()
linha()
print("5. resolver_revisao.py | acoes e mapa de transicao")
linha()
r = Path("resolver_revisao.py")
if r.is_file():
    txt_r = r.read_text(encoding="utf-8-sig")
    for k, l in enumerate(txt_r.splitlines(), 1):
        if re.match(r"^(ACAO_|MAPA_ACAO_STATUS|campos_manuais)", l.strip()) or \
           re.search(r"MAPA_ACAO_STATUS\s*=", l):
            print("  %4d | %s" % (k, l.strip()[:92]))
    print()
    for nome in ("resolver", "aplicar_acao", "decidir", "processar"):
        if re.search(r"^def %s\(" % nome, txt_r, re.M):
            print(fonte(txt_r, nome, "resolver_revisao.py"))
            break
    else:
        print("  (funcoes principais:)")
        for l in txt_r.splitlines():
            if l.startswith("def "):
                print("    %s" % l.strip()[:80])
else:
    print("  ausente")

print()
linha()
print("6. ONDE APARECE 'agrupado' NOS MODULOS DO NUCLEO")
linha()
NUCLEO = ["main.py", "pipeline.py", "persistence.py", "conciliation_engine.py",
          "resolver_revisao.py", "config.py", "database.py", "telas/baixas.py"]
for nome in NUCLEO:
    p = Path(nome)
    if not p.is_file():
        continue
    achados = [(k, l.strip()) for k, l in
               enumerate(p.read_text(encoding="utf-8-sig").splitlines(), 1)
               if re.search(r"agrup", l, re.I)]
    if not achados:
        continue
    print()
    print("  %s (%d)" % (nome, len(achados)))
    for k, l in achados[:14]:
        print("    %4d | %s" % (k, l[:88]))
    if len(achados) > 14:
        print("    ... e mais %d" % (len(achados) - 14))

print()
linha()
print("7. COMO UMA CORRECAO MANUAL SOBREVIVE AO REPROCESSAR")
linha()
for nome in ("pipeline.py", "persistence.py"):
    p = Path(nome)
    if not p.is_file():
        continue
    print("  %s:" % nome)
    for k, l in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), 1):
        if "campos_manuais" in l:
            print("    %4d | %s" % (k, l.strip()[:88]))

print()
print("fim. nada foi alterado.")
