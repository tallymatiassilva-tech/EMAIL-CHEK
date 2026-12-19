from pathlib import Path
import ast

ARQ = Path("pipeline.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_extrair_com_cache" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

A = "                dados = extrair_por_tipo(p, tipo)"
n = src.count(A)
if n != 1:
    raise SystemExit("ABORTADO: chamada de extrair_por_tipo encontrada %dx." % n)

HELPER = '''_CACHE_EXTRACAO: dict = {}


def _extrair_com_cache(p: Path, tipo: str) -> dict:
    """Extrai uma vez por arquivo e reaproveita o resultado.

    detalhar_remessa roda a cada rerun do Streamlit, e cada rerun fazia
    OCR dos tres PDFs de novo (~9s). Na tela de revisao, cada tecla
    digitada num campo dispara um rerun: sem cache, corrigir uma remessa
    virava espera de minutos.

    A chave inclui mtime_ns e tamanho do arquivo. Se o PDF for
    substituido, o cache cai sozinho. Devolve copia para o chamador nao
    alterar o objeto guardado.
    """
    import copy

    try:
        st = p.stat()
        chave = (str(p), st.st_mtime_ns, st.st_size, tipo)
    except OSError:
        return extrair_por_tipo(p, tipo)

    if chave not in _CACHE_EXTRACAO:
        _CACHE_EXTRACAO[chave] = extrair_por_tipo(p, tipo)
    return copy.deepcopy(_CACHE_EXTRACAO[chave])


'''

ANCORA = "def detalhar_remessa("
if src.count(ANCORA) != 1:
    raise SystemExit("ABORTADO: ancora de detalhar_remessa ambigua.")

src = src.replace(ANCORA, HELPER + ANCORA)
src = src.replace(A, "                dados = _extrair_com_cache(p, tipo)")

ast.parse(src)
bak = Path("pipeline_antes_cache.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("_extrair_com_cache inserido; OCR roda uma vez por PDF. Backup:", bak.name)
