"""Le a UF pelo nome do estado no cabecalho do documento.

A guia DARE nao imprime campo "UF:" — poe o estado por extenso no alto
("GOVERNO DO ESTADO DE RORAIMA"). O rotulo UF: existe em layout de NF-e,
nao neste, e por isso o campo saia vazio.

Modulo autonomo, sem import de pdf_reader: se o pdf_reader passar a
importar daqui, um import circular quebraria os dois.
"""
import unicodedata

_UF_POR_ESTADO = {
    "ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM",
    "BAHIA": "BA", "CEARA": "CE", "DISTRITO FEDERAL": "DF",
    "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA",
    "MATO GROSSO DO SUL": "MS", "MATO GROSSO": "MT", "MINAS GERAIS": "MG",
    "PARAIBA": "PB", "PARANA": "PR", "PERNAMBUCO": "PE", "PIAUI": "PI",
    "PARA": "PA", "RIO GRANDE DO NORTE": "RN", "RIO GRANDE DO SUL": "RS",
    "RIO DE JANEIRO": "RJ", "RONDONIA": "RO", "RORAIMA": "RR",
    "SANTA CATARINA": "SC", "SAO PAULO": "SP", "SERGIPE": "SE",
    "TOCANTINS": "TO",
}

_GATILHOS = ("GOVERNO", "ESTADO", "FAZENDA", "SECRETARIA")
_NOMES = sorted(_UF_POR_ESTADO, key=len, reverse=True)


def _sem_acento(txt: str) -> str:
    n = unicodedata.normalize("NFKD", txt)
    return "".join(c for c in n if not unicodedata.combining(c))


def uf_por_nome_estado(texto: str, rotulo_log: dict | None = None) -> str | None:
    """Devolve a UF ou None. Olha so as primeiras linhas.

    Exige uma palavra de cabecalho na mesma linha do estado, senao um
    endereco de cliente no meio do documento viraria UF.

    Nomes maiores vem antes na lista, senao MATO GROSSO casaria dentro
    de MATO GROSSO DO SUL.
    """
    for i, linha in enumerate((texto or "").splitlines()[:15]):
        b = _sem_acento(linha.upper())
        b = "".join(c if (c.isalpha() or c == " ") else " " for c in b)
        b = " ".join(b.split())
        if not any(p in b for p in _GATILHOS):
            continue
        for nome in _NOMES:
            if nome in b:
                uf = _UF_POR_ESTADO[nome]
                if rotulo_log is not None:
                    rotulo_log["uf"] = "cabecalho:estado_%s|linha_%d" % (uf, i)
                return uf
    return None
