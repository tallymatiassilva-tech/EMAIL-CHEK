import ast, shutil, sys
from pathlib import Path

ALVO = Path("outlook_reader.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: outlook_reader.py nao encontrado.")
src = ALVO.read_text(encoding="utf-8-sig")
if "_COM_THREAD_GUARD" in src:
    sys.exit("ABORTADO: patch ja aplicado.")
if "_resetar_outlook" not in src or "_obter_outlook" not in src:
    sys.exit("ABORTADO: funcoes esperadas nao existem. Nada alterado.")

BLOCO = '''

# --- _COM_THREAD_GUARD ---------------------------------------------------
# O Streamlit executa o script em uma thread nova a cada interacao.
# Objeto COM do Outlook criado em uma thread e usado em outra derruba o
# processo com 0xC0000005 (-1073741819), sem traceback. Este bloco
# inicializa o COM na thread atual e descarta a conexao antiga quando a
# thread muda. Nenhuma linha acima foi alterada.
import threading as _thr_com

_COM_LOCAL = _thr_com.local()


def _com_preparar():
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pass
    if getattr(_COM_LOCAL, "tid", None) != _thr_com.get_ident():
        try:
            _resetar_outlook()
        except Exception:
            pass
        _COM_LOCAL.tid = _thr_com.get_ident()


def _com_envelopar(funcao):
    def _envoltorio(*args, **kwargs):
        _com_preparar()
        return funcao(*args, **kwargs)
    _envoltorio.__name__ = getattr(funcao, "__name__", "_envoltorio")
    _envoltorio._com_guard = True
    return _envoltorio


for _nome_com in (
    "_obter_outlook",
    "listar_pastas",
    "listar_emails_reembolso",
    "listar_emails_recursivo",
    "processar_email",
    "coletar_todos",
    "validar_pasta_destino",
):
    _alvo_com = globals().get(_nome_com)
    if callable(_alvo_com) and not getattr(_alvo_com, "_com_guard", False):
        globals()[_nome_com] = _com_envelopar(_alvo_com)
'''

novo = src.rstrip() + "\n" + BLOCO
ast.parse(novo)
shutil.copy2(ALVO, "outlook_reader_antes_com_thread.bak")
ALVO.write_text(novo, encoding="utf-8")
print("PATCH APLICADO em outlook_reader.py")
print("backup: outlook_reader_antes_com_thread.bak")
