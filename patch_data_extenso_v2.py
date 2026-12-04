import ast, hashlib, re, shutil, sys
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

print("=== linhas com nome_pagador no arquivo ===")
for i, l in enumerate(src.split("\n"), 1):
    if "nome_pagador" in l:
        print("  L%-5d %s" % (i, l.strip()[:110]))
print()

# ------------------------------------------------------------------ 1) ROTULOS
for nome, novo in (
    ("ROTULOS_VALOR_CLIENTE", '    r"^v{1,3}alor\\b",\n'),
    ("ROTULOS_DATA_CLIENTE", '    r"data\\s*(?:e\\s*hora\\s*)?da\\s*transa",\n'),
):
    marca = nome + " = (\n"
    if src.count(marca) != 1:
        sys.exit("ABORTADO: nao achei %s." % nome)
    i = src.find(marca) + len(marca)
    src = src[:i] + novo + src[i:]
    print("rotulo inserido em", nome)

# ------------------------------------------------------------------ 2) HELPERS
HELPERS = r'''
# ---------------------------------------------------------------------------
# DATA POR EXTENSO E GUARDA DE CNPJ (OCR de print de app bancario)
# ---------------------------------------------------------------------------

MESES_EXTENSO = {
    "janeiro": "01", "fevereiro": "02", "marco": "03", "abril": "04",
    "maio": "05", "junho": "06", "julho": "07", "agosto": "08",
    "setembro": "09", "outubro": "10", "novembro": "11", "dezembro": "12",
}

RE_DATA_EXTENSO = re.compile(r"\b(\d{1,2})\s*de\s*([a-z]{4,9})\s*de\s*(\d{4})\b")

CNPJ_JADLOG_DIGITOS = "04884082000135"


def _data_extenso(texto: str, rotulo_log: dict, campo: str):
    """Le data escrita por extenso: 'sexta-feira, 06 de novembro de 2026'.

    Print de app bancario raramente traz dd/mm/aaaa no corpo. Sem isso o
    campo ficava NAO_LIDO e a remessa ia para conferencia mesmo com o
    comprovante legivel.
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
print("helpers inseridos antes de extrair_por_tipo")

# ------------------------------------------------------- 3) DATA REEMBOLSO
ANCORA = '        (r"comprovante\\s*emitido\\s*em",) + ROTULOS_DATA_CLIENTE,\n'
if src.count(ANCORA) != 1:
    sys.exit("ABORTADO: nao achei a chamada de data_reembolso.")

p = src.find(ANCORA)
fim = src.find("\n    )\n", p)
if fim < 0:
    sys.exit("ABORTADO: nao achei o fim do bloco de data_reembolso.")
fim += len("\n    )\n")

EXTRA = '''
    if campos["data_reembolso"] is None:
        campos["data_reembolso"] = _data_extenso(
            texto, rotulo_log, "data_reembolso"
        )
'''
src = src[:fim] + EXTRA + src[fim:]
print("fallback de data por extenso inserido")

# --------------------------------------------------------------- 4) GUARDA
GUARDA = '''    # O CNPJ que aparece perto de "CPF / CNPJ" no print bancario e o do
    # dono da chave PIX, que e a Jadlog. Gravar como CNPJ do pagador
    # marcaria divergencia falsa na planilha.
    if campos.get("cnpj_pagador"):
        if re.sub(r"\\D", "", str(campos["cnpj_pagador"])) == CNPJ_JADLOG_DIGITOS:
            rotulo_log.pop("cnpj_pagador", None)
            campos["cnpj_pagador"] = None

'''


def posicao_guarda(texto):
    """Tenta tres ancoras, da mais especifica para a mais generica."""
    for padrao in (
        r'^    campos\["nome_pagador"\]\s*=',
        r'^    campos\["autenticacao"\]\s*=',
    ):
        m = re.search(padrao, texto, re.M)
        if m:
            return m.start(), padrao
    i = texto.find("def _extrair_comprovante_cliente(")
    if i >= 0:
        j = texto.find("\ndef ", i + 1)
        trecho = texto[i: j if j > 0 else len(texto)]
        k = trecho.rfind("    return campos")
        if k >= 0:
            return i + k, "return campos de _extrair_comprovante_cliente"
    return -1, ""


pos, usada = posicao_guarda(src)
if pos < 0:
    sys.exit("ABORTADO: nao achei nenhuma ancora para a guarda de CNPJ.")
src = src[:pos] + GUARDA + src[pos:]
print("guarda de CNPJ inserida pela ancora:", usada)

# ------------------------------------------------------------- 5) VALIDAR
for obrig in ("RE_DATA_EXTENSO", "_data_extenso(", "CNPJ_JADLOG_DIGITOS",
              'r"^v{1,3}alor', "extenso:data_por_extenso"):
    if obrig not in src:
        sys.exit("ABORTADO: falta %r no resultado." % obrig)

ast.parse(src)

bak = Path("pdf_reader_antes_extenso_%s.py"
           % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(ALVO, bak)
if hashlib.sha256(bak.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
    sys.exit("ABORTADO: backup nao confere.")

ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print()
print("PATCH APLICADO em pdf_reader.py")
print("backup:", bak.name)
