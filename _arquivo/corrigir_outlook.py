from pathlib import Path
import ast, re

ALVO = Path("outlook_reader.py")
raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_obter_outlook" in src:
    raise SystemExit("ABORTADO: patch ja aplicado em %s." % ALVO.name)

PADRAO = re.compile(r'(?:win32com\.client\.)?Dispatch\(\s*["\']Outlook\.Application["\']\s*\)')
ocorrencias = PADRAO.findall(src)
if not ocorrencias:
    raise SystemExit("ABORTADO: nao achei Dispatch('Outlook.Application').")

src = PADRAO.sub("_obter_outlook()", src)

HELPER = '''

# --------------------------------------------------------------------------
# Conexao resiliente com o Outlook.
#
# O erro 0x800401FD ("objeto nao conectado ao servidor") aparece quando o
# Outlook reinicia ou quando o objeto COM e usado numa thread diferente da
# que o criou - o que acontece a cada rerun do Streamlit.
#
# _obter_outlook() valida o objeto antes de devolver e recria quando morto.
# A referencia fica num atributo da propria funcao, sem global no modulo.
# --------------------------------------------------------------------------
def _obter_outlook():
    """Devolve o Outlook conectado, recriando se o objeto morreu."""
    import pythoncom
    import win32com.client

    app = getattr(_obter_outlook, "_app", None)
    if app is not None:
        try:
            app.GetNamespace("MAPI")   # chamada barata de validacao
            return app
        except Exception:
            _obter_outlook._app = None

    pythoncom.CoInitialize()
    app = win32com.client.Dispatch("Outlook.Application")
    _obter_outlook._app = app
    return app


def _resetar_outlook():
    """Descarta a conexao atual. A proxima chamada cria outra."""
    _obter_outlook._app = None
'''

src = src.rstrip("\n") + "\n" + HELPER
ast.parse(src)

bak = Path(ALVO.stem + "_antes_reconexao.py.bak")
bak.write_bytes(raw)
ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK |", len(ocorrencias), "Dispatch trocado(s) | backup:", bak.name)
