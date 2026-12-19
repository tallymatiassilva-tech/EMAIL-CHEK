"""Inspeciona a tela de Consulta bloco por bloco. Somente leitura.

POR QUE
  ver_consulta.py provou que nao ha excecao: o app entra em Consulta sem
  erro. Logo o problema e de layout ou de bloco que renderiza vazio.

FAZ QUATRO COISAS
  1. versao do Streamlit e componentes disponiveis
  2. elementos que a tela de Consulta produz (abas, markdown, tabelas)
  3. detecta menu de navegacao duplicado (sidebar + corpo)
  4. roda cada bloco da tela isolado e conta o que ele produz

NAO ALTERA NADA. NAO ESCREVE NO BANCO.
"""
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def l(c="-", n=72):
    print(c * n)


ATRIBUTOS = ("title", "header", "subheader", "markdown", "caption", "divider",
             "tabs", "columns", "expander", "radio", "button", "selectbox",
             "multiselect", "text_input", "number_input", "checkbox",
             "dataframe", "table", "metric", "json", "error", "warning",
             "info", "success", "exception")

import streamlit as st
print()
l("=")
print("1. AMBIENTE")
l("=")
print("  streamlit: %s" % st.__version__)
for nome in ("tabs", "columns", "expander", "metric", "dataframe", "dialog"):
    print("  st.%-12s %s" % (nome, "existe" if hasattr(st, nome) else "AUSENTE"))

from streamlit.testing.v1 import AppTest

print()
l("=")
print("2. ELEMENTOS DA TELA DE CONSULTA")
l("=")

at = AppTest.from_file("main.py", default_timeout=180)
at.run()
try:
    for w in at.radio:
        if "onsult" in " ".join(str(o) for o in w.options):
            w.set_value([o for o in w.options if "onsult" in str(o)][0]).run()
            break
except Exception as e:
    print("  nao trocou para Consulta: %s" % e)

print("  %-14s %6s %8s" % ("elemento", "corpo", "sidebar"))
for nome in ATRIBUTOS:
    corpo = getattr(at, nome, None)
    side = getattr(at.sidebar, nome, None)
    nc = len(corpo) if corpo is not None else 0
    ns = len(side) if side is not None else 0
    if nc or ns:
        print("  %-14s %6d %8d" % (nome, nc, ns))

exc = list(at.exception)
print()
print("  excecoes: %d" % len(exc))
for e in exc:
    print("     %s: %s" % (getattr(e, "type", "?"), str(getattr(e, "message", e))[:120]))

print()
l("=")
print("3. MENU DUPLICADO?")
l("=")

def rotulos(seq):
    out = []
    for w in seq:
        out.append(tuple(str(o) for o in w.options))
    return out


main_radios = rotulos(at.radio)
side_radios = rotulos(at.sidebar.radio)
print("  radios no corpo  : %d" % len(main_radios))
print("  radios na sidebar: %d" % len(side_radios))
comuns = [r for r in main_radios if r in side_radios]
if comuns:
    print("  DUPLICADO: as mesmas opcoes aparecem nos dois lugares")
    for r in comuns[:2]:
        print("     %s" % (list(r)[:6],))
    print("  -> se o menu aparece duas vezes na tela, e isso que parece quebrado")
else:
    print("  sem duplicacao de menu")

print()
l("=")
print("4. CADA BLOCO DA TELA, ISOLADO")
l("=")

BLOCOS = [
    ("main", "_dashboard"),
    ("main", "_estatisticas"),
    ("main", "_layouts"),
    ("registro", "painel_ao_vivo"),
    ("planilha_drive", "tela_planilha"),
]

tmpdir = Path(tempfile.mkdtemp())
for mod, fn in BLOCOS:
    print()
    print("  %s.%s()" % (mod, fn))
    arq = tmpdir / ("_bloco_%s.py" % fn)
    arq.write_text(
        "import streamlit as st\n"
        "import %s\n"
        "getattr(%s, %r)()\n" % (mod, mod, fn),
        encoding="utf-8")
    try:
        a = AppTest.from_file(str(arq), default_timeout=180)
        a.run()
        excs = list(a.exception)
        total = 0
        for nome in ATRIBUTOS:
            v = getattr(a, nome, None)
            if v is not None:
                total += len(v)
        print("     elementos: %d" % total)
        for e in excs:
            print("     EXCECAO: %s" % getattr(e, "type", "?"))
            print("        %s" % str(getattr(e, "message", e))[:200])
            for ln in str(getattr(e, "stack_trace", "")).splitlines()[-8:]:
                print("        %s" % ln[:66])
        if not excs and total == 0:
            print("     -> NADA RENDERIZADO: a aba aparece vazia por isso")
        elif not excs:
            print("     -> renderizou sem erro")
    except Exception as e:
        print("     NAO EXECUTOU: %s: %s" % (type(e).__name__, e))
    finally:
        try:
            arq.unlink()
        except Exception:
            pass

try:
    tmpdir.rmdir()
except Exception:
    pass

print()
l("=")
print("5. LEITURA")
l("=")
print("  bloco com 0 elementos  -> a aba fica vazia, parece quebrada")
print("  bloco com excecao      -> aparece erro so quando a aba abre")
print("  menu duplicado         -> os dois seletores aparecem na tela")
print("  nada disso            -> preciso de um print da tela de Consulta")
print()
print("fim. nada foi alterado.")
