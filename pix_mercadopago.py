"""Leitura de campos do comprovante de Pix. Modulo puro, testavel sozinho.

FORMATO
  As colunas de data do banco usam DD/MM/AAAA (confirmado: 398 de 400
  valores em data_vencimento). Por isso FORMATO_PADRAO = "dmy".

  Isso importa: _pendencias_de_divergencia compara datas como TEXTO
  (data_reemb < data_pg). Se este modulo devolvesse ISO, a comparacao
  passaria a errar em silencio.

POR QUE NAO USA _data_extenso DO pdf_reader
  Ele le "21 de agosto de 2026" mas nao le "21/agosto/2026", que e o
  formato do Mercado Pago. Aqui os dois padroes sao aceitos.

RODA O AUTOTESTE
  python pix_mercadopago.py
"""
import re
import unicodedata

FORMATO_PADRAO = "dmy"

MESES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5,
    "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
    "novembro": 11, "dezembro": 12,
}
ABREV = {
    "jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12,
}


def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s))
                   if unicodedata.category(c) != "Mn")


def mes_por_nome(nome):
    """Numero do mes a partir de 'agosto', 'AGO', 'marco' ou 'março'."""
    if not nome:
        return None
    n = _sem_acento(nome).strip().lower().strip(".").strip()
    if n in MESES:
        return MESES[n]
    if n in ABREV:
        return ABREV[n]
    if len(n) >= 3:
        for k, v in MESES.items():
            if k.startswith(n):
                return v
    return None


def data_extenso(texto, formato=None):
    """Data com mes por extenso. Aceita barras, hifen e 'de'.

    formato='dmy' -> '21/08/2026'   (padrao, igual ao banco)
    formato='iso' -> '2026-08-21'
    """
    if not texto:
        return None
    formato = formato or FORMATO_PADRAO

    PADROES = (
        r"(\d{1,2})\s*[/\-.]\s*([A-Za-z\u00C0-\u017F]{3,})\s*[/\-.]\s*(\d{2,4})",
        r"(\d{1,2})\s+de\s+([A-Za-z\u00C0-\u017F]{3,})\.?\s+de\s+(\d{2,4})",
    )
    for pad in PADROES:
        for m in re.finditer(pad, texto):
            mes = mes_por_nome(m.group(2))
            if not mes:
                continue
            dia = int(m.group(1))
            ano = int(m.group(3))
            if ano < 100:
                ano += 2000
            if not 1 <= dia <= 31:
                continue
            if formato == "iso":
                return "%04d-%02d-%02d" % (ano, mes, dia)
            return "%02d/%02d/%04d" % (dia, mes, ano)
    return None


def id_transacao(texto):
    """ID da transacao Pix, ou o numero do Mercado Pago como alternativa."""
    if not texto:
        return None
    padroes = (
        r"ID\s+de\s+transa\w*\s*Pix[^\n]*\n\s*([A-Za-z0-9]{16,})",
        r"ID\s+de\s+transa\w*\s*Pix\s*[:\-]?\s*([A-Za-z0-9]{16,})",
        r"\b(E\d{18,}[A-Za-z0-9]*)\b",
    )
    for p in padroes:
        m = re.search(p, texto, re.I | re.M)
        if m:
            return m.group(1).strip()
    m = re.search(
        r"transa\w*\s+do\s+Mercado\s+Pago[^\n]*\n\s*(\d{6,})", texto, re.I)
    if m:
        return m.group(1).strip()
    return None


def nome_pagador(texto):
    """Nome de quem pagou, a partir do bloco 'Origem e destino'.

    Informativo. O OCR costuma colar palavras; serve para conferencia
    humana, nao para decidir status.
    """
    if not texto:
        return None
    m = re.search(r"Origem\s+e\s+destino\s*\n", texto, re.I)
    if not m:
        return None
    linhas = []
    for linha in texto[m.end():].splitlines():
        t = linha.strip()
        if not t:
            if linhas:
                break
            continue
        if re.search(r"CNPJ|Mercado\s+Pago|BANCO|transa|Atendimento"
                     r"|Ouvidoria", t, re.I):
            break
        linhas.append(re.sub(r"^[^A-Za-z0-9]+", "", t))
        if len(linhas) >= 3:
            break
    if not linhas:
        return None
    junto = re.sub(r"\s+", " ", " ".join(linhas)).strip(" .-")
    return junto or None


if __name__ == "__main__":
    TEXTO = """mercado
pago
& Comprovante de Pix
21/agosto/2026 às 12:34:40.
R$ 13º?
Origem e destino
& VIACOTTONINDUSTRIA DE MALHAS E
LENCOISLTDA .-
Mercado Pago
CNPJ: 28.338.300/0001-02
a
Jadlog Logistica S.a
BANCO DO BRASIL S.A.
CNPJ: 04.884.082/0001-35
N.º transação do Mercado Pago
174012752045
ID de transação Pix
E10573521202608211534DZvx4nNN7N1
Atendimento ao cliente
0800 637 7246
Ouvidoria
0800 688 4365"""

    print()
    print("=" * 72)
    print("AUTOTESTE (texto real do OCR deste comprovante)")
    print("=" * 72)

    d = data_extenso(TEXTO)
    print("  data (padrao dmy) : %r  %s"
          % (d, "ok" if d == "21/08/2026" else "FALHOU"))
    d2 = data_extenso(TEXTO, formato="iso")
    print("  data (iso)        : %r  %s"
          % (d2, "ok" if d2 == "2026-08-21" else "FALHOU"))

    i = id_transacao(TEXTO)
    esperado = "E10573521202608211534DZvx4nNN7N1"
    print("  id_transacao      : %r  %s"
          % (i, "ok" if i == esperado else "FALHOU"))
    print("  nome_pagador      : %r" % nome_pagador(TEXTO))
    print("     (OCR cola palavras; serve para conferencia humana)")

    print()
    print("  casos extras de data:")
    for amostra in ("21/agosto/2026", "21 de agosto de 2026",
                    "31/dez/2026", "05/08/2026", "sem data aqui"):
        print("     %-24r -> %r" % (amostra, data_extenso(amostra)))
    print()
    print("fim.")
