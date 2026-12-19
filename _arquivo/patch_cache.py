import ast
import re
from pathlib import Path

ALVO = Path("main.py")
if not ALVO.is_file():
    raise SystemExit("ABORTADO: main.py nao esta nesta pasta.")

raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

if "_pendencias_cacheadas" in src:
    raise SystemExit("ABORTADO: main.py ja tem o cache aplicado.")
if "import streamlit as st" not in src:
    raise SystemExit("ABORTADO: nao achei 'import streamlit as st' em main.py.")
if "def _selo" in src or "_selo(" in src:
    raise SystemExit("ABORTADO: ja existe _selo em main.py.")

subs = []
for alvo, novo in (
    ("pipeline.listar_pendencias()", "_pendencias_cacheadas(_selo())"),
    ("pipeline.contar_pendencias()", "_contagem_cacheadas(_selo())"),
    ("pipeline.listar_incompletas()", "_incompletas_cacheadas(_selo())"),
):
    n = src.count(alvo)
    if n:
        src = src.replace(alvo, novo)
        subs.append("%s -> %d" % (alvo, n))

padrao = re.compile(r"(?m)^([ \t]*)st\.rerun\(\)[ \t]*$")
n_rerun = len(padrao.findall(src))
src = padrao.sub(
    lambda m: m.group(1) + "_invalidar_cache()\n" + m.group(1) + "st.rerun()",
    src,
)

BLOCO = '''# ---------------------------------------------------------------------------
# CACHE DAS CONSULTAS DE PENDENCIA
#
# listar_pendencias() le todas as remessas em revisao, abre o JSON de
# estados de cada uma e remonta a lista inteira. A tela chamava isso a
# cada render, entao toda interacao pagava o custo de novo.
#
# O cache usa um selo no session_state como chave. Toda acao que grava no
# banco incrementa o selo e o cache e descartado. A tela nunca mostra
# pendencia ja resolvida.
# ---------------------------------------------------------------------------


def _selo() -> int:
    """Versao dos dados. Muda sempre que algo e gravado no banco."""
    return st.session_state.get("selo_dados", 0)


def _invalidar_cache() -> None:
    """Marca os dados como alterados; a proxima leitura recalcula."""
    st.session_state["selo_dados"] = _selo() + 1


@st.cache_data(ttl=300, show_spinner=False)
def _pendencias_cacheadas(selo: int) -> list:
    """pipeline.listar_pendencias() com cache. O selo e a chave."""
    return pipeline.listar_pendencias()


@st.cache_data(ttl=300, show_spinner=False)
def _contagem_cacheadas(selo: int) -> dict:
    """Contagem por tipo, derivada da lista ja cacheada."""
    contagem = {}
    for item in _pendencias_cacheadas(selo):
        tipo = item.get("tipo_pendencia")
        contagem[tipo] = contagem.get(tipo, 0) + 1
    return contagem


@st.cache_data(ttl=300, show_spinner=False)
def _incompletas_cacheadas(selo: int) -> list:
    """pipeline.listar_incompletas() com cache."""
    return pipeline.listar_incompletas()


'''

m = re.search(r"(?m)^(?:@st\.|def )", src)
if not m:
    raise SystemExit("ABORTADO: nao achei ponto de insercao em main.py.")
src = src[:m.start()] + BLOCO + src[m.start():]

ast.parse(src)
Path("main_antes_cache.py.bak").write_bytes(raw)
ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))

print("main.py OK")
for s in subs:
    print("  substituido:", s)
if not subs:
    print("  AVISO: nenhuma chamada de pendencia encontrada — confira os nomes.")
print("  st.rerun() com invalidacao de cache:", n_rerun)
print("backup: main_antes_cache.py.bak")
