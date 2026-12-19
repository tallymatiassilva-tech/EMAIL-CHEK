import re
from pathlib import Path

ALVO = Path("outlook_reader.py")
raw = ALVO.read_bytes()
texto = raw.decode("utf-8-sig")
nl = "\r\n" if "\r\n" in texto else "\n"
t = texto.replace("\r\n", "\n")

if "_descobrir_erros_com" in t:
    raise SystemExit("JA CORRIGIDO")

marca = t.find("# GUARDRAIL:")
if marca == -1:
    raise SystemExit("ABORTADO: bloco GUARDRAIL nao encontrado")

sep = t.rfind("# ---", 0, marca)
base = t[:(sep if sep != -1 else marca)].rstrip("\n") + "\n"

for mod in ("functools", "inspect", "logging"):
    if not re.search(r"(?m)^(?:import|from)\s+%s\b" % mod, base):
        pos = 0
        for f in re.finditer(r"(?m)^from __future__.*\n", base):
            pos = f.end()
        if not pos:
            pos = re.search(r"(?m)^(?:import|from)\s+\S+", base).start()
        base = base[:pos] + "import %s\n" % mod + base[pos:]

BLOCO = """
# ---------------------------------------------------------------------------
# GUARDRAIL: falha de Outlook nunca derruba a sessao
#
# Converte SOMENTE erro de COM em OutlookIndisponivel. Bug de codigo
# (ValueError, KeyError) continua subindo como traceback: mensagem de Outlook
# para problema de pasta seria enganosa.
# ---------------------------------------------------------------------------


def _descobrir_erros_com():
    tipos = []
    for nome in ("pythoncom", "pywintypes"):
        try:
            mod = __import__(nome)
        except Exception:
            continue
        tipo = getattr(mod, "com_error", None)
        if isinstance(tipo, type) and tipo not in tipos:
            tipos.append(tipo)
    return tuple(tipos)


_ERROS_COM = _descobrir_erros_com()
if not _ERROS_COM:
    logging.getLogger(__name__).warning(
        "com_error nao encontrado: guardrail do Outlook inerte"
    )


def _eh_falha_de_com(exc):
    if _ERROS_COM:
        return isinstance(exc, _ERROS_COM)
    nome = type(exc).__name__.lower()
    return "com_error" in nome or "comerror" in nome


def _guardrail_outlook(fn):
    @functools.wraps(fn)
    def _envolvida(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except OutlookIndisponivel:
            raise
        except Exception as exc:
            if not _eh_falha_de_com(exc):
                raise
            logging.getLogger(__name__).exception("falha de COM em %s", fn.__name__)
            raise OutlookIndisponivel(
                "Nao foi possivel falar com o Outlook agora. "
                "Feche e reabra o Outlook e tente de novo."
            ) from exc
    return _envolvida


_protegidas = []
_puladas = []

for _nome, _obj in list(globals().items()):
    if _nome.startswith("_") or isinstance(_obj, type) or not callable(_obj):
        continue
    if getattr(_obj, "__module__", None) != __name__:
        continue
    if inspect.isgeneratorfunction(_obj) or inspect.isasyncgenfunction(_obj):
        _puladas.append(_nome)
        continue
    globals()[_nome] = _guardrail_outlook(_obj)
    _protegidas.append(_nome)

del _nome, _obj
"""

novo = base + "\n" + BLOCO.lstrip("\n")
compile(novo, "outlook_reader.py", "exec")
Path("outlook_reader_antes_guard.py.bak").write_bytes(raw)
ALVO.write_bytes(novo.replace("\n", nl).encode("utf-8"))
print("OK: guardrail reconstruido")
print("linha 52:", "CRUA (ainda com {e})" if "conectar ao Outlook: {e}" in novo else "limpa")
