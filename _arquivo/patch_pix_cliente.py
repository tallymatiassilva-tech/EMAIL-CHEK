import ast, hashlib, shutil, sys
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- ALVO 1
CLS = Path("document_classifier.py")
src = CLS.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")

if "_regras_pix_cliente" in src:
    sys.exit("ABORTADO: a regra de PIX do cliente ja esta no classificador.")

REGRA = '''CNPJ_JADLOG_DIGITOS = "04884082000135"

MARCADORES_RECEBEDOR = (
    "dados do recebedor",
    "dados do destinatario",
    "conta de destino",
    "destinatario",
    "recebedor",
    "favorecido",
)


def _apenas_digitos(texto):
    return re.sub("[^0-9]", "", texto or "")


def _regras_pix_cliente(texto):
    """Detecta o comprovante em que o CLIENTE paga a Jadlog.

    Cobre o print de app bancario, em que o OCR perde os rotulos que o
    dicionario de sinais espera ("dados do recebedor", "chave pix"):

    - a Jadlog aparece no bloco de destino ou na chave de faturamento;
    - o CNPJ da Jadlog aparece no documento;
    - existe uma conta de origem de outro banco.

    Nesses casos a Jadlog e RECEBEDORA e o documento e o comprovante do
    cliente. O comprovante da Jadlog pagando o tributo nao tem conta de
    origem nem chave de faturamento, e continua sendo decidido pela
    direcao do pagamento.
    """
    up = texto.upper()
    if "JADLOG" not in up:
        return None

    t = texto.lower()
    tem_cnpj = CNPJ_JADLOG_DIGITOS in _apenas_digitos(texto)
    tem_chave = "@jadlog.com.br" in t

    for marcador in MARCADORES_RECEBEDOR:
        bloco = _extrair_bloco(t, marcador, 500)
        if bloco and "jadlog" in bloco:
            return TipoDoc.COMP_CLIENTE, 92.0

    if "conta de origem" in t and (tem_cnpj or tem_chave):
        return TipoDoc.COMP_CLIENTE, 90.0

    if tem_chave and tem_cnpj:
        return TipoDoc.COMP_CLIENTE, 88.0

    return None


'''

ancora_def = "def _pontuar(texto: str, sinais: dict[str, int])"
if src.count(ancora_def) != 1:
    sys.exit("ABORTADO: nao achei _pontuar no classificador.")
src = src.replace(ancora_def, REGRA + ancora_def, 1)

ancora_chamada = (
    "    # ------------------------------------------------------------------\n"
    "    # 2) DIREÇÃO DO PAGAMENTO.\n"
)
if src.count(ancora_chamada) != 1:
    sys.exit("ABORTADO: nao achei o bloco 2) DIREÇÃO DO PAGAMENTO.")

CHAMADA = '''    # ------------------------------------------------------------------
    # 1.5) REGRAS POR CONTEUDO: PIX DO CLIENTE.
    # Roda depois da guia e antes da direcao: o print de app bancario nao
    # traz os rotulos que a direcao procura, mas traz a Jadlog como
    # destinataria e uma conta de origem de outro banco.
    # ------------------------------------------------------------------
    regra_pix = _regras_pix_cliente(texto)
    if regra_pix:
        tipo_pix, conf_pix = regra_pix
        log.info(
            "%s -> %s (%.1f%%) por regra de PIX do cliente",
            caminho.name,
            tipo_pix,
            conf_pix,
        )
        return tipo_pix, conf_pix

'''
src = src.replace(ancora_chamada, CHAMADA + ancora_chamada, 1)

ast.parse(src)

# ---------------------------------------------------------------- ALVO 2
OL = Path("outlook_reader.py")
txt = OL.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")

if "RE_NUMERO_SOLTO" in txt:
    sys.exit("ABORTADO: o fallback de assunto ja esta no outlook_reader.")

ANTIGO = '''def _extrair_remessa(assunto: str) -> str | None:
    if not assunto:
        return None
    m = RE_REMESSA.search(assunto)
    return m.group(1) if m else None'''

NOVO = '''RE_NUMERO_SOLTO = re.compile(r"(?<![0-9])([0-9]{14})(?![0-9])")


def _extrair_remessa(assunto: str) -> str | None:
    """Numero da remessa no assunto.

    Aceita o formato oficial e, como reserva, o numero de 14 digitos em
    qualquer posicao. O fallback existe porque o comprovante do cliente
    chega em e-mail de outro assunto, como "Conhecimento: <numero>" ou
    "Re: <numero>", e antes era descartado antes de qualquer leitura.
    """
    if not assunto:
        return None
    m = RE_REMESSA.search(assunto)
    if m:
        return m.group(1)
    m = RE_NUMERO_SOLTO.search(assunto)
    return m.group(1) if m else None'''

if txt.count(ANTIGO) != 1:
    sys.exit("ABORTADO: nao achei _extrair_remessa no formato esperado.")
txt = txt.replace(ANTIGO, NOVO, 1)

ast.parse(txt)

# ---------------------------------------------------------------- GRAVAR
marca = datetime.now().strftime("%Y%m%d_%H%M%S")
for alvo, conteudo in ((CLS, src), (OL, txt)):
    raw = alvo.read_bytes()
    bak = alvo.with_name("%s_antes_pixcliente_%s.py" % (alvo.stem, marca))
    shutil.copy2(alvo, bak)
    if hashlib.sha256(bak.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
        sys.exit("ABORTADO: backup de %s nao confere." % alvo.name)
    alvo.write_bytes(
        conteudo.replace("\n", "\r\n" if b"\r\n" in raw else "\n").encode("utf-8")
    )
    print("PATCH APLICADO em", alvo.name, "| backup:", bak.name)
