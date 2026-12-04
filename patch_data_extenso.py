import ast, hashlib, shutil, sys
from datetime import datetime
from pathlib import Path

ALVO = Path("pdf_reader.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: pdf_reader.py nao esta nesta pasta.")

raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

if "RE_DATA_EXTENSO" in src:
    sys.exit("ABORTADO: a correcao ja esta aplicada.")


def inserir_no_topo_de_tupla(texto, nome, linhas):
    """Insere entradas no inicio de uma tupla de rotulos."""
    marca = nome + " = (\n"
    if texto.count(marca) != 1:
        return None
    i = texto.find(marca) + len(marca)
    return texto[:i] + linhas + texto[i:]


VALOR_NOVO = '    r"^v{1,3}alor\\b",\n'
DATA_NOVO = '    r"data\\s*(?:e\\s*hora\\s*)?da\\s*transa",\n'

src = inserir_no_topo_de_tupla(src, "ROTULOS_VALOR_CLIENTE", VALOR_NOVO)
if src is None:
    sys.exit("ABORTADO: nao achei ROTULOS_VALOR_CLIENTE.")

src = inserir_no_topo_de_tupla(src, "ROTULOS_DATA_CLIENTE", DATA_NOVO)
if src is None:
    sys.exit("ABORTADO: nao achei ROTULOS_DATA_CLIENTE.")

HELPERS = r'''
# ---------------------------------------------------------------------------
# DATA POR EXTENSO E GUARDA DE CNPJ (OCR de print de app bancario)
# ---------------------------------------------------------------------------

MESES_EXTENSO = {
    "janeiro": "01",
    "fevereiro": "02",
    "marco": "03",
    "abril": "04",
    "maio": "05",
    "junho": "06",
    "julho": "07",
    "agosto": "08",
    "setembro": "09",
    "outubro": "10",
    "novembro": "11",
    "dezembro": "12",
}

RE_DATA_EXTENSO = re.compile(r"\b(\d{1,2})\s*de\s*([a-z]{4,9})\s*de\s*(\d{4})\b")

CNPJ_JADLOG_DIGITOS = "04884082000135"


def _data_extenso(texto: str, rotulo_log: dict, campo: str):
    """Le data escrita por extenso: 'sexta-feira, 06 de novembro de 2026'.

    Print de app bancario raramente traz dd/mm/aaaa no corpo: a data sai
    por extenso. Sem isso o campo ficava NAO_LIDO e a remessa ia para
    conferencia mesmo com o comprovante legivel.
    """
    for linha in texto.split("\n"):
        m = RE_DATA_EXTENSO.search(_sem_acento(linha.lower()))
        if not m:
            continue
        mes = MESES_EXTENSO.get(m.group(2))
        if not mes:
            continue
        try:
            d = _data_valida("%02d/%s/%s" % (int(m.group(1)), mes, m.group(3)))
        except Exception:
            d = None
        if d:
            rotulo_log[campo] = "extenso:data_por_extenso"
            return d
    return None


'''

marca_tipo = "def extrair_por_tipo("
if src.count(marca_tipo) != 1:
    sys.exit("ABORTADO: nao achei extrair_por_tipo.")
src = src.replace(marca_tipo, HELPERS + marca_tipo, 1)

ANCORA = '        (r"comprovante\\s*emitido\\s*em",) + ROTULOS_DATA_CLIENTE,\n'
if src.count(ANCORA) != 1:
    sys.exit("ABORTADO: nao achei a chamada de data_reembolso.")

p = src.find(ANCORA)
fim = src.find("\n    )\n", p)
if fim < 0:
    sys.exit("ABORTADO: nao achei o fim do bloco de data_reembolso.")

EXTRA = r'''
    if campos["data_reembolso"] is None:
        campos["data_reembolso"] = _data_extenso(
            texto, rotulo_log, "data_reembolso"
        )
'''
fim += len("\n    )\n")
src = src[:fim] + EXTRA + src[fim:]

NOME_PAGADOR = '    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)\n'
if src.count(NOME_PAGADOR) != 1:
    sys.exit("ABORTADO: nao achei a linha de nome_pagador.")

GUARDA = r'''    # O CNPJ que aparece perto de "CPF / CNPJ" no print bancario e o do
    # dono da chave PIX, que e a Jadlog. Gravar como CNPJ do pagador
    # marcaria divergencia falsa na planilha.
    if campos.get("cnpj_pagador"):
        if re.sub(r"\D", "", str(campos["cnpj_pagador"])) == CNPJ_JADLOG_DIGITOS:
            rotulo_log.pop("cnpj_pagador", None)
            campos["cnpj_pagador"] = None

'''
src = src.replace(NOME_PAGADOR, GUARDA + NOME_PAGADOR, 1)

for obrig in ("RE_DATA_EXTENSO", "_data_extenso(", "CNPJ_JADLOG_DIGITOS", 'r"^v{1,3}alor'):
    if obrig not in src:
        sys.exit("ABORTADO: falta %r no resultado." % obrig)

ast.parse(src)

bak = Path("pdf_reader_antes_extenso_%s.py" % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(ALVO, bak)
if hashlib.sha256(bak.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
    sys.exit("ABORTADO: backup nao confere.")

ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("PATCH APLICADO em pdf_reader.py")
print("backup:", bak.name)
