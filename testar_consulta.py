"""Testa as partes da tela Consulta fora do Streamlit.

POR QUE
  A Consulta desenha tres abas (_dashboard, _estatisticas, _layouts) e,
  depois, painel_ao_vivo() e tela_planilha(). Qualquer uma delas pode
  estar quebrando. Aqui cada uma roda isolada e o erro aparece com o
  traceback completo, sem precisar de porta nem de navegador.

AVISO
  Rodando fora do runtime do Streamlit, as chamadas st.* emitem avisos
  de "missing ScriptRunContext". Sao inofensivos e nao sao o problema.
"""
import sys
import traceback

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def tentar(rotulo, fn):
    print()
    print("=" * 70)
    print(rotulo)
    print("=" * 70)
    try:
        r = fn()
        print("  OK")
        if r is not None:
            print("  retorno: %r" % (r,))[:200]
        return True
    except Exception as e:
        print("  FALHOU: %s: %s" % (type(e).__name__, e))
        print()
        traceback.print_exc()
        return False


print("cwd:", __import__("pathlib").Path(".").resolve())

for modulo in ("config", "database", "pipeline", "registro",
               "ao_vivo", "planilha_drive", "telas"):
    tentar("import %s" % modulo, lambda m=modulo: __import__(m))

import main as app


def _aba(nome):
    def rodar():
        getattr(app, nome)()
    return rodar


for nome in ("_dashboard", "_estatisticas", "_layouts"):
    if hasattr(app, nome):
        tentar("main.%s()" % nome, _aba(nome))
    else:
        print()
        print("main.%s() nao existe" % nome)

tentar("painel_ao_vivo()",
       lambda: __import__("registro", fromlist=["x"]).painel_ao_vivo())
tentar("tela_planilha()",
       lambda: __import__("planilha_drive", fromlist=["x"]).tela_planilha())

print()
print("fim.")
