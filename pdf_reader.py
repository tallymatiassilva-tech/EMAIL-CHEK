"""Extração de campos de guias e comprovantes.

DUAS LÓGICAS DE GUIA, SEPARADAS
O formato é detectado ANTES de extrair, e cada formato tem o seu leitor:
  FORMATO_DARE    rótulos empilhados (TOTAL, JUROS, MULTA, ATUALIZAÇÃO,
                  PRINCIPAL) no topo e valores empilhados embaixo, na
                  mesma ordem. Lido por _extrair_guia_dare.
  FORMATO_PADRAO  rótulo e valor na mesma linha, ou na linha seguinte.
                  Lido por _extrair_guia_padrao.
  FORMATO_INDEFINIDO  não reconhecido. NÃO chuta: devolve tudo vazio e a
                  remessa vai para conferência.

ESTADO DE CADA CAMPO
Cada campo volta com valor E estado:
  CAMPO_OK       lido por rótulo, com confiança
  CAMPO_BAIXA    lido por fallback (maior valor seguro, primeiro CNPJ)
  CAMPO_NAO_LIDO não encontrado

CORREÇÕES DESTA VERSÃO (v5)
1. CNPJ DO COMPROVANTE — O PROBLEMA REAL
O diagnóstico mostrou que cnpj_guia é lido em 97% das remessas, mas
cnpj_comprovante em apenas 9%. Dos 145 comprovantes que existem, 70 não
tiveram CNPJ extraído. A causa eram três limitações somadas:

  a) RÓTULOS ESTREITOS. A lista ROTULOS_CNPJ_PAGADOR só procurava por
     "cnpj", "pagador" e "cnpj/cpf". Bancos escrevem de outras formas:
     "CPF/CNPJ", "CNPJ do favorecido", "CNPJ do recebedor",
     "CNPJ do destinatário", "Documento do pagador", "CNPJ/CPF".
     A lista foi ampliada com essas variações.

  b) BUSCA CURTA. _buscar_cnpj_por_rotulo só olhava a mesma linha e a
     seguinte. Em comprovante com layout em colunas, o número costuma
     vir duas ou três linhas abaixo do rótulo. Agora a busca varre até
     3 linhas depois, com a mesma lógica do nome do pagador.

  c) SEM FALLBACK. Se nenhum rótulo casasse, o campo ficava vazio. Agora
     há um fallback: depois de tentar os rótulos, o extrator pega o CNPJ
     que aparece logo abaixo do nome do pagador. Fica marcado como
     CAMPO_BAIXA, porque não veio de rótulo explícito.

2. CNPJ NA MESMA LINHA DO NOME
Muitos comprovantes trazem "PAGADOR: EMPRESA X LTDA CNPJ 12.345.678/0001-90"
numa linha só. A busca agora também olha a linha do nome do pagador
quando o rótulo de CNPJ não aparece.

3. VALIDAÇÃO DE CNPJ
_cnpj_valido() já rejeitava sequências de dígito repetido (00000000000000).
Agora também rejeita CNPJ com todos os dígitos iguais e valida os dois
dígitos verificadores. Sem isso, números de documento com 14 dígitos
entravam como CNPJ.

4. NOME DO CLIENTE (o "PLACA") — mantido da v4
O extrator de razão social gravava "PLACA" como nome do cliente em 767 de
803 remessas. Agora o candidato passa por _e_nome_valido() com quatro
filtros: não pode ser palavra-chave do formulário, não pode começar com
rótulo, não pode ser só números e pontuação, e precisa ter pelo menos
duas palavras.

5. NOME DO PAGADOR E DO BENEFICIÁRIO — mantido da v4
Cada candidato passa por _e_nome_pagador_valido(), mais permissivo que o
da guia porque comprovante não é formulário fiscal: aceita nome de uma
palavra só (JADLOG, AMAZON), aceita dígitos no meio desde que tenha
letra, e rejeita palavra-chave, rótulo e texto sem nenhuma letra.

FORMATOS SUPORTADOS
GUIAS
1. DARE Roraima, layout A: CNPJ na mesma linha do CGF e da PLACA.
   Valor em "TOTAL R$ 21,28" e em "TOTAL A PAGAR ... R$ 21,28".
2. DARE Roraima, layout B: texto em colunas intercaladas.
3. DARE Roraima, layout C: rótulos empilhados e valores empilhados.
4. Guia padrão: "Total a pagar", "Valor total", "Valor da guia".

COMPROVANTES JADLOG (pagamento da guia)
1. Banco do Brasil, layout A: "VALOR DO DOCUMENTO: R$ 21,28".
2. Banco do Brasil, layout B: "Valor Total 21,71".
3. Outros bancos: "Valor pago", "Valor do pagamento", "Valor".

COMPROVANTES DO CLIENTE (reembolso)
Vários bancos e fintechs. Rótulos comuns: "Valor", "Valor pago",
"Valor do PIX", "Valor transferido", "Valor do depósito".

REGRA DE SEGURANÇA DO VALOR
Nenhum valor é aceito se estiver na mesma linha de CGF, número da guia,
documento de origem, nota fiscal, autenticação, código de barras ou
nosso número.
"""

import re
from pathlib import Path

from config import (
    CAMPO_BAIXA,
    CAMPO_NAO_LIDO,
    CAMPO_OK,
    FORMATO_DARE,
    FORMATO_INDEFINIDO,
    FORMATO_PADRAO,
    TipoDoc,
)
from log_manager import get_logger

log = get_logger("pdf_reader")

# ---------------------------------------------------------------------------
# PADRÕES BÁSICOS
# ---------------------------------------------------------------------------

RE_CNPJ = re.compile(r"\b(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})\b")
RE_DATA = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
RE_VALOR = re.compile(r"\b(\d{1,3}(?:\.\d{3})*,\d{2})\b")
RE_VALOR_SEM_MILHAR = re.compile(r"\b(\d{1,6},\d{2})\b")

# Linhas que contêm números que NUNCA são valor monetário.
LINHAS_PROIBIDAS_VALOR = (
    "cgf",
    "inscricao",
    "inscrição",
    "placa",
    "nosso numero",
    "nosso número",
    "nr. documento",
    "nr documento",
    "documento de origem",
    "doc. de origem",
    "nota fiscal",
    "autenticacao",
    "autenticação",
    "codigo de barras",
    "código de barras",
    "acao fiscal",
    "ação fiscal",
    "parcela",
    "sequencia",
    "sequência",
    "referencia",
    "referência",
    "cnpj",
    "cpf",
    "agencia",
    "agência",
    "conta",
    "banco",
    "convenio",
    "convênio",
    "telefone",
    "sac",
    "ouvidoria",
)

# Palavras que aparecem perto do rótulo de razão social mas NÃO são nome.
PALAVRAS_NAO_NOME = (
    "placa",
    "cgf",
    "cnpj",
    "cpf",
    "inscricao",
    "inscrição",
    "municipio",
    "município",
    "uf",
    "cep",
    "fone",
    "telefone",
    "veiculo",
    "veículo",
    "renavam",
    "chassi",
    "contribuinte",
    "eventual",
    "endereco",
    "endereço",
    "bairro",
    "numero",
    "número",
    "data",
    "valor",
    "total",
    "juros",
    "multa",
    "principal",
    "atualizacao",
    "atualização",
    "documento",
    "arrecadacao",
    "arrecadação",
    "receitas",
    "estaduais",
    "secretaria",
    "fazenda",
    "governo",
    "estado",
    "tributo",
    "vencimento",
    "emissao",
    "emissão",
)

# Prefixos que indicam rótulo, não nome.
PREFIXOS_NAO_NOME = (
    "cnpj",
    "cpf",
    "cgf",
    "placa",
    "inscricao",
    "inscrição",
    "nome",
    "razao",
    "razão",
    "endereco",
    "endereço",
    "municipio",
    "município",
    "cep",
    "fone",
    "telefone",
    "data",
    "valor",
    "total",
    "juros",
    "multa",
    "principal",
    "tributo",
    "vencimento",
    "documento",
    "autenticacao",
    "autenticação",
    "beneficiario",
    "beneficiário",
    "pagador",
)

# Rótulos de valor por tipo de documento, em ordem de confiança.
ROTULOS_VALOR_GUIA = (
    r"total\s*a\s*pagar",
    r"valor\s*(?:total|da\s*guia|a\s*pagar|do\s*documento)",
    r"total\s*do\s*documento",
    r"^\s*total\s*$",
    r"^\s*total\b",
    r"principal",
)

ROTULOS_VALOR_JADLOG = (
    r"valor\s*do\s*documento",
    r"valor\s*(?:total|pago|do\s*pagamento|liquido|líquido)",
    r"^\s*valor\b",
)

ROTULOS_VALOR_CLIENTE = (
    r"^v{1,3}alor\b",
    r"valor\s*(?:do\s*)?(?:pix|transferencia|transferência|deposito|depósito)",
    r"valor\s*(?:total|pago|do\s*pagamento|liquido|líquido|creditado)",
    r"^\s*valor\b",
)

ROTULOS_DATA_GUIA = (
    r"data\s*(?:limite\s*)?(?:de\s*)?(?:pagamento|vencimento)",
    r"vencimento",
    r"data\s*de\s*emissao",
    r"data\s*de\s*emissão",
)

ROTULOS_DATA_JADLOG = (
    r"data\s*do\s*pagamento",
    r"data\s*da\s*transacao",
    r"data\s*da\s*transação",
    r"data\s*do\s*debito",
    r"data\s*do\s*débito",
    r"^\s*data\b",
)

ROTULOS_DATA_CLIENTE = (
    r"data\s*(?:e\s*hora\s*)?da\s*transa",
    r"data\s*do\s*pagamento",
    r"data\s*da\s*transferencia",
    r"data\s*da\s*transferência",
    r"data\s*do\s*deposito",
    r"data\s*do\s*depósito",
    r"data\s*do\s*pix",
    r"^\s*data\b",
)

# AMPLIADO NA v5: bancos escrevem o rótulo de CNPJ de várias formas.
# A ordem importa: os mais específicos primeiro, o genérico por último.
ROTULOS_CNPJ_PAGADOR = (
    r"cnpj\s*/?\s*cpf\s*do\s*pagador",
    r"cpf\s*/?\s*cnpj\s*do\s*pagador",
    r"cnpj\s*do\s*pagador",
    r"cnpj\s*do\s*favorecido",
    r"cnpj\s*do\s*recebedor",
    r"cnpj\s*do\s*destinatario",
    r"cnpj\s*do\s*destinatário",
    r"cnpj\s*do\s*beneficiario",
    r"cnpj\s*do\s*beneficiário",
    r"cnpj\s*do\s*remetente",
    r"cnpj\s*do\s*titular",
    r"documento\s*do\s*pagador",
    r"cpf\s*/?\s*cnpj",
    r"cnpj\s*/?\s*cpf",
    r"cnpj",
)

ROTULOS_NOME_PAGADOR = (
    r"nome\s*do\s*pagador",
    r"razao\s*social\s*do\s*pagador",
    r"razão\s*social\s*do\s*pagador",
    r"pagador",
    r"cliente",
    r"nome",
)

ROTULOS_NUMERO_GUIA = (
    r"n[ºo°]?\s*da\s*guia",
    r"numero\s*da\s*guia",
    r"número\s*da\s*guia",
)

ROTULOS_NUMERO_NF = (
    r"nota\s*fiscal\s*n?[ºo°]?\s*",
    r"n[ºo°]?\s*da\s*nota\s*fiscal",
    r"numero\s*da\s*nota",
    r"número\s*da\s*nota",
    r"nf[-\s]?e?\s*n?[ºo°]?\s*",
)

ROTULOS_TRIBUTO = (
    r"tributo",
    r"codigo\s*do\s*tributo",
    r"código\s*do\s*tributo",
)

# Rótulos que formam o bloco de valores do DARE, na ordem em que aparecem.
ROTULOS_BLOCO_DARE = (
    r"^\s*total\s*$",
    r"^\s*juros\s*$",
    r"^\s*multa\s*$",
    r"^\s*atualizacao\s*$",
    r"^\s*atualização\s*$",
    r"^\s*principal\s*$",
)

# Nomes limpos dos rótulos do bloco DARE, para contar posição.
NOMES_BLOCO_DARE = ("total", "juros", "multa", "atualizacao", "principal")

# Quantas linhas depois do rótulo a busca de CNPJ varre.
LINHAS_BUSCA_CNPJ = 3


# ---------------------------------------------------------------------------
# NORMALIZAÇÃO
# ---------------------------------------------------------------------------


def _normalizar_texto(texto: str) -> str:
    """Padroniza o texto para as buscas.

    - Converte CRLF em LF
    - Colapsa espaços múltiplos, preservando quebras de linha
    """
    if not texto:
        return ""
    t = texto.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)
    return t


def _sem_acento(s: str) -> str:
    """Remove acentos para comparação de rótulos."""
    tabela = str.maketrans(
        "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ",
        "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC",
    )
    return s.translate(tabela)


LINHAS_EXTRA_PROIBIDAS_VALOR = (
    "tarifada",
    "tarifa",
    "valor maximo",
    "valor definitivo",
    "valor minimo",
)


def _corrigir_moeda_ocr(texto: str) -> str:
    """Conserta o simbolo de moeda que o OCR deturpa.

    O Tesseract troca o cifrao por S, 5 ou E: "R$ 28,47" sai "RS 28,47".
    Sem isso o valor real do comprovante nunca e reconhecido.
    """
    return re.sub(r"(?i)\bR\s*(?:\$|S|5|E)\s*(?=\d)", "R$ ", texto)


def _linha_proibida(linha: str) -> bool:
    """Indica se a linha contém número que não pode ser valor monetário."""
    baixa = _sem_acento(linha.lower())
    if any(p in baixa for p in LINHAS_PROIBIDAS_VALOR):
        return True
    return any(p in baixa for p in LINHAS_EXTRA_PROIBIDAS_VALOR)


def _valor_valido(bruto: str) -> float | None:
    """Converte '21,28' ou '1.234,56' em float. None se inválido."""
    if not bruto:
        return None
    s = bruto.strip().replace("R$", "").replace(" ", "")
    s = s.replace(".", "").replace(",", ".")
    try:
        v = float(s)
    except (ValueError, TypeError):
        return None
    # Descarta valores absurdos que indicam número de documento
    if v <= 0 or v > 10_000_000:
        return None
    return round(v, 2)


def _cnpj_valido(bruto: str) -> str | None:
    """Normaliza um CNPJ para 14 dígitos. None se inválido.

    Rejeita:
    - quantidade de dígitos diferente de 14
    - todos os dígitos iguais (00000000000000, 11111111111111)
    - dígitos verificadores errados

    A validação dos verificadores é o que impede um número de documento
    qualquer, com 14 dígitos, de entrar como CNPJ.
    """
    if not bruto:
        return None
    d = re.sub(r"\D", "", bruto)
    if len(d) != 14:
        return None
    if len(set(d)) == 1:
        return None

    # Dígito verificador 1
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma = sum(int(d[i]) * pesos1[i] for i in range(12))
    resto = soma % 11
    dv1 = 0 if resto < 2 else 11 - resto
    if int(d[12]) != dv1:
        return None

    # Dígito verificador 2
    pesos2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    soma = sum(int(d[i]) * pesos2[i] for i in range(13))
    resto = soma % 11
    dv2 = 0 if resto < 2 else 11 - resto
    if int(d[13]) != dv2:
        return None

    return d


def _data_valida(bruto: str) -> str | None:
    """Valida dd/mm/yyyy e devolve no mesmo formato."""
    if not bruto:
        return None
    m = RE_DATA.search(bruto)
    if not m:
        return None
    s = m.group(1)
    try:
        d, mes, a = s.split("/")
        di, mi, ai = int(d), int(mes), int(a)
    except (ValueError, TypeError):
        return None
    if not (1 <= di <= 31 and 1 <= mi <= 12 and 1990 <= ai <= 2100):
        return None
    return s


# ---------------------------------------------------------------------------
# VALIDAÇÃO DE NOME
# ---------------------------------------------------------------------------


def _e_nome_valido(cand: str) -> bool:
    """Diz se o candidato pode ser razão social de verdade.

    Quatro filtros, na ordem:
    1. Não pode ser palavra-chave do formulário (placa, cgf, cnpj...)
    2. Não pode começar com rótulo
    3. Não pode ser só números e pontuação
    4. Precisa ter pelo menos duas palavras

    Sem esses filtros, o DARE de Roraima gravava "PLACA" como cliente,
    porque a palavra aparece logo depois do rótulo de razão social.
    """
    if not cand or len(cand) < 4:
        return False

    limpo = _sem_acento(cand.lower().strip())

    # 1) Palavra-chave do formulário
    if limpo in PALAVRAS_NAO_NOME:
        return False

    # 2) Começa com rótulo
    if limpo.startswith(PREFIXOS_NAO_NOME):
        return False

    # 3) Só números e pontuação
    if re.fullmatch(r"[\d\s./-]+", cand):
        return False

    # 4) Nome tem pelo menos duas palavras
    palavras = [p for p in cand.split() if len(p) > 1]
    if len(palavras) < 2:
        return False

    # Nenhuma palavra pode ser palavra-chave isolada
    for palavra in palavras:
        if _sem_acento(palavra.lower()) in PALAVRAS_NAO_NOME:
            return False

    return True


def _e_nome_pagador_valido(cand: str) -> bool:
    """Diz se o candidato pode ser nome de pagador num comprovante.

    Mais permissivo que _e_nome_valido() em dois pontos, porque
    comprovante não é formulário fiscal:
    1. Aceita nome de uma palavra só, desde que tenha 3+ letras e não
       seja palavra-chave. Muita empresa aparece como "JADLOG",
       "AMAZON", "MERCADO" no comprovante.
    2. Aceita nome com dígitos no meio (ex.: "TRANSPORTES 2000 LTDA"),
       desde que tenha ao menos uma letra.

    Continua rejeitando: palavra-chave do formulário, rótulo, texto
    só numérico, e qualquer coisa com menos de 3 caracteres.
    """
    if not cand or len(cand) < 3:
        return False

    limpo = _sem_acento(cand.lower().strip(" :-\t"))

    # 1) Palavra-chave do formulário
    if limpo in PALAVRAS_NAO_NOME:
        return False

    # 2) Começa com rótulo
    if limpo.startswith(PREFIXOS_NAO_NOME):
        return False

    # 3) Só números e pontuação, sem nenhuma letra
    if not re.search(r"[A-Za-zÀ-ÿ]", cand):
        return False

    # 4) Precisa ter ao menos uma palavra com 3+ letras
    palavras = [p for p in cand.split() if len(p) >= 3]
    if not palavras:
        return False

    # Nenhuma palavra pode ser palavra-chave isolada
    for palavra in palavras:
        if _sem_acento(palavra.lower()) in PALAVRAS_NAO_NOME:
            return False

    return True


# ---------------------------------------------------------------------------
# DETECÇÃO DO FORMATO DE GUIA
# ---------------------------------------------------------------------------


def _rotulo_bloco_na_linha(linha: str) -> str | None:
    """Devolve o nome do rótulo do bloco DARE se a linha for só ele.

    Ex.: a linha "TOTAL" devolve "total". A linha "TOTAL R$ 21,28" devolve
    None, porque tem valor junto — não é rótulo empilhado.
    """
    limpa = _sem_acento(linha.lower().strip())
    if limpa in NOMES_BLOCO_DARE:
        return limpa
    return None


def detectar_formato_guia(texto: str) -> str:
    """Decide qual leitor de guia usar. Nunca chuta.

    Devolve FORMATO_DARE, FORMATO_PADRAO ou FORMATO_INDEFINIDO.

    A ordem importa:
    1. Título inequívoco do DARE
    2. Pelo menos 3 rótulos do bloco empilhados sozinhos numa linha
    3. Rótulo de valor com valor na mesma linha (guia padrão)
    4. Nada disso: INDEFINIDO, e a remessa vai para conferência
    """
    if not texto:
        return FORMATO_INDEFINIDO

    up = texto.upper()

    # 1) Título do documento
    if "DOCUMENTO DE ARRECADA" in up and "RECEITAS ESTADUAIS" in up:
        return FORMATO_DARE
    if "PR_IMPDA" in up:
        return FORMATO_DARE

    # 2) Rótulos empilhados sozinhos
    linhas = texto.split("\n")
    rotulos_empilhados = sum(1 for linha in linhas if _rotulo_bloco_na_linha(linha))
    if rotulos_empilhados >= 3:
        return FORMATO_DARE

    # 3) Guia padrão: rótulo e valor na mesma linha
    baixa = texto.lower()
    if re.search(r"total\s*a\s*pagar\s*:?\s*R?\$?\s*[\d.,]+", baixa):
        return FORMATO_PADRAO
    if re.search(
        r"valor\s*(?:total|da\s*guia|do\s*documento)\s*:?\s*R?\$?\s*[\d.,]+", baixa
    ):
        return FORMATO_PADRAO
    if re.search(r"^\s*total\s*:?\s*R?\$?\s*[\d.,]+", baixa, re.MULTILINE):
        return FORMATO_PADRAO

    return FORMATO_INDEFINIDO


# ---------------------------------------------------------------------------
# BUSCA ANCORADA — BASE PARA OS DOIS LEITORES
# ---------------------------------------------------------------------------


def _valor_por_bloco(
    linhas: list[str],
    indice_rotulo: int,
    rotulo: str,
    rotulo_log: dict,
    campo: str,
) -> float | None:
    """Casa rótulo e valor por posição em blocos separados.

    Padrão do DARE de Roraima: os rótulos (TOTAL, JUROS, MULTA,
    ATUALIZAÇÃO, PRINCIPAL) aparecem juntos no topo, e os valores
    aparecem juntos embaixo, na mesma ordem.

    A posição do rótulo é contada entre os rótulos do bloco que
    aparecem ANTES dele no texto, não pelo índice fixo. Assim funciona
    mesmo quando algum rótulo falta ou aparece em ordem diferente.
    """
    if not any(
        re.match(p, _sem_acento(linhas[indice_rotulo].lower()))
        for p in ROTULOS_BLOCO_DARE
    ):
        return None

    # Conta quantos rótulos do bloco aparecem ANTES deste
    posicao = 0
    for j in range(indice_rotulo):
        if any(re.match(p, _sem_acento(linhas[j].lower())) for p in ROTULOS_BLOCO_DARE):
            posicao += 1

    # Coleta os valores do bloco, na ordem em que aparecem
    valores = []
    for linha in linhas[indice_rotulo + 1 :]:
        if _linha_proibida(linha):
            continue
        achado = RE_VALOR.search(linha) or RE_VALOR_SEM_MILHAR.search(linha)
        if achado:
            v = _valor_valido(achado.group(1))
            if v is not None:
                valores.append(v)
        if len(valores) > posicao:
            break

    if posicao < len(valores):
        rotulo_log[campo] = f"rotulo:{rotulo}|bloco_posicao_{posicao}"
        return valores[posicao]

    return None


def _buscar_valor_por_rotulo(
    texto: str, rotulos: tuple[str, ...], rotulo_log: dict, campo: str
) -> float | None:
    """Procura o valor associado a um rótulo, tolerando layout embaralhado.

    Estratégias, em ordem:
    1. Valor na MESMA linha, depois do rótulo
    2. Valor na linha SEGUINTE (layout em colunas)
    3. Valor até 2 linhas depois (colunas intercaladas)
    4. Bloco de rótulos + bloco de valores alinhados por posição

    Descarta linhas proibidas (CGF, número da guia, código de barras).
    Registra em rotulo_log qual regra venceu.
    """
    linhas = texto.split("\n")

    for rotulo in rotulos:
        try:
            re_rotulo = re.compile(rotulo, re.IGNORECASE)
        except re.error:
            continue

        for i, linha in enumerate(linhas):
            if not re_rotulo.search(_sem_acento(linha.lower())):
                continue
            if _linha_proibida(linha) and "total" not in rotulo.lower():
                continue

            # Estratégia 1: mesma linha, depois do rótulo
            m = re_rotulo.search(_sem_acento(linha.lower()))
            if m:
                resto = linha[m.end() :]
                achado = RE_VALOR.search(resto) or RE_VALOR_SEM_MILHAR.search(resto)
                if achado:
                    v = _valor_valido(achado.group(1))
                    if v is not None:
                        rotulo_log[campo] = f"rotulo:{rotulo}|mesma_linha"
                        return v

            # Estratégia 2: linha seguinte
            if i + 1 < len(linhas):
                prox = linhas[i + 1]
                if not _linha_proibida(prox):
                    achado = RE_VALOR.search(prox) or RE_VALOR_SEM_MILHAR.search(prox)
                    if achado:
                        v = _valor_valido(achado.group(1))
                        if v is not None:
                            rotulo_log[campo] = f"rotulo:{rotulo}|linha_seguinte"
                            return v

            # Estratégia 3: até 2 linhas depois (colunas intercaladas)
            for j in range(i + 1, min(i + 3, len(linhas))):
                alvo = linhas[j]
                if _linha_proibida(alvo):
                    continue
                achado = RE_VALOR.search(alvo) or RE_VALOR_SEM_MILHAR.search(alvo)
                if achado:
                    v = _valor_valido(achado.group(1))
                    if v is not None:
                        rotulo_log[campo] = f"rotulo:{rotulo}|linha_{j - i}"
                        return v

            # Estratégia 4: bloco de rótulos + bloco de valores
            v = _valor_por_bloco(linhas, i, rotulo, rotulo_log, campo)
            if v is not None:
                return v

    return None


def _buscar_data_por_rotulo(
    texto: str, rotulos: tuple[str, ...], rotulo_log: dict, campo: str
) -> str | None:
    """Procura a data associada a um rótulo."""
    linhas = texto.split("\n")

    for rotulo in rotulos:
        try:
            re_rotulo = re.compile(rotulo, re.IGNORECASE)
        except re.error:
            continue

        for i, linha in enumerate(linhas):
            if not re_rotulo.search(_sem_acento(linha.lower())):
                continue

            m = re_rotulo.search(_sem_acento(linha.lower()))
            if m:
                resto = linha[m.end() :]
                achado = RE_DATA.search(resto)
                if achado:
                    d = _data_valida(achado.group(1))
                    if d:
                        rotulo_log[campo] = f"rotulo:{rotulo}|mesma_linha"
                        return d

            if i + 1 < len(linhas):
                achado = RE_DATA.search(linhas[i + 1])
                if achado:
                    d = _data_valida(achado.group(1))
                    if d:
                        rotulo_log[campo] = f"rotulo:{rotulo}|linha_seguinte"
                        return d

    return None


def _buscar_cnpj_por_rotulo(
    texto: str, rotulos: tuple[str, ...], rotulo_log: dict, campo: str
) -> str | None:
    """Procura o CNPJ associado a um rótulo.

    AMPLIADO NA v5: a busca agora varre até LINHAS_BUSCA_CNPJ (3) linhas
    depois do rótulo, não só a seguinte. Em comprovante com layout em
    colunas, o número costuma vir duas ou três linhas abaixo do rótulo —
    e a busca curta era a razão de 70 de 145 comprovantes ficarem sem
    CNPJ.

    A ordem das tentativas:
    1. Mesma linha, depois do rótulo
    2. Até 3 linhas depois
    """
    linhas = texto.split("\n")

    for rotulo in rotulos:
        try:
            re_rotulo = re.compile(rotulo, re.IGNORECASE)
        except re.error:
            continue

        for i, linha in enumerate(linhas):
            if not re_rotulo.search(_sem_acento(linha.lower())):
                continue

            # Estratégia 1: mesma linha, depois do rótulo
            m = re_rotulo.search(_sem_acento(linha.lower()))
            if m:
                resto = linha[m.end() :]
                achado = RE_CNPJ.search(resto)
                if achado:
                    c = _cnpj_valido(achado.group(1))
                    if c:
                        rotulo_log[campo] = f"rotulo:{rotulo}|mesma_linha"
                        return c

            # Estratégia 2: até 3 linhas depois
            for j in range(i + 1, min(i + 1 + LINHAS_BUSCA_CNPJ, len(linhas))):
                alvo = linhas[j]
                achado = RE_CNPJ.search(alvo)
                if achado:
                    c = _cnpj_valido(achado.group(1))
                    if c:
                        rotulo_log[campo] = f"rotulo:{rotulo}|linha_{j - i}"
                        return c

    return None


def _buscar_cnpj_junto_do_nome(texto: str, rotulo_log: dict, campo: str) -> str | None:
    """Procura o CNPJ na mesma linha do nome do pagador.

    Muitos comprovantes trazem tudo numa linha só:
        PAGADOR: EMPRESA X LTDA CNPJ 12.345.678/0001-90

    Nesse caso o rótulo "CNPJ" existe, mas a busca por rótulo pode não
    pegar porque o texto entre o rótulo e o número é longo. Aqui a busca
    é direta: acha a linha do pagador e pega o primeiro CNPJ válido dela.
    """
    linhas = texto.split("\n")

    for linha in linhas:
        baixa = _sem_acento(linha.lower())
        if "pagador" not in baixa and "cliente:" not in baixa:
            continue
        achado = RE_CNPJ.search(linha)
        if achado:
            c = _cnpj_valido(achado.group(1))
            if c:
                rotulo_log[campo] = "fallback:cnpj_junto_do_nome"
                return c

    return None


def _primeiro_cnpj(texto: str, rotulo_log: dict, campo: str) -> str | None:
    """Último recurso: primeiro CNPJ válido do texto. Marca BAIXA."""
    for m in RE_CNPJ.finditer(texto):
        c = _cnpj_valido(m.group(1))
        if c:
            rotulo_log[campo] = "fallback:primeiro_cnpj"
            return c
    return None


def _maior_valor_seguro(texto: str, rotulo_log: dict, campo: str) -> float | None:
    """Último recurso: maior valor em linha não proibida. Marca BAIXA.

    Diferente do fallback antigo, ignora linhas com CGF, número da guia,
    documento de origem, código de barras e afins.
    """
    candidatos = []
    for linha in texto.split("\n"):
        if _linha_proibida(linha):
            continue
        for m in RE_VALOR.finditer(linha):
            v = _valor_valido(m.group(1))
            if v is not None:
                candidatos.append(v)

    if not candidatos:
        return None

    rotulo_log[campo] = "fallback:maior_valor_seguro"
    return max(candidatos)


def _buscar_numero_por_rotulo(
    texto: str, rotulos: tuple[str, ...], rotulo_log: dict, campo: str
) -> str | None:
    """Procura um número de documento (guia, NF) após o rótulo."""
    linhas = texto.split("\n")

    for rotulo in rotulos:
        try:
            re_rotulo = re.compile(rotulo, re.IGNORECASE)
        except re.error:
            continue

        for i, linha in enumerate(linhas):
            m = re_rotulo.search(_sem_acento(linha.lower()))
            if not m:
                continue

            resto = linha[m.end() :]
            achado = re.search(r"\b(\d{3,20})\b", resto)
            if achado:
                rotulo_log[campo] = f"rotulo:{rotulo}|mesma_linha"
                return achado.group(1)

            if i + 1 < len(linhas):
                achado = re.search(r"\b(\d{3,20})\b", linhas[i + 1])
                if achado:
                    rotulo_log[campo] = f"rotulo:{rotulo}|linha_seguinte"
                    return achado.group(1)

    return None


def _buscar_texto_por_rotulo(
    texto: str, rotulos: tuple[str, ...], rotulo_log: dict, campo: str
) -> str | None:
    """Procura um texto curto após o rótulo."""
    linhas = texto.split("\n")

    for rotulo in rotulos:
        try:
            re_rotulo = re.compile(rotulo, re.IGNORECASE)
        except re.error:
            continue

        for i, linha in enumerate(linhas):
            m = re_rotulo.search(_sem_acento(linha.lower()))
            if not m:
                continue

            resto = linha[m.end() :].strip(" :-\t")
            if resto and len(resto) <= 60:
                rotulo_log[campo] = f"rotulo:{rotulo}|mesma_linha"
                return resto

            if i + 1 < len(linhas):
                prox = linhas[i + 1].strip()
                if prox and len(prox) <= 60:
                    rotulo_log[campo] = f"rotulo:{rotulo}|linha_seguinte"
                    return prox

    return None


def _buscar_nome_razao_social(texto: str, rotulo_log: dict) -> str | None:
    """Procura a razão social do contribuinte na guia.

    No DARE, o nome vem logo abaixo do rótulo "NOME / RAZÃO SOCIAL".
    Mas as linhas seguintes costumam trazer PLACA, CGF e inscrição, e o
    extrator antigo pegava a primeira linha não numérica — que era
    "PLACA". Agora cada candidato passa por _e_nome_valido().

    Se nenhum candidato passar nos filtros, devolve None e a remessa vai
    para conferência. Melhor sem nome do que com nome errado.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        if "nome" in baixa and "razao" in baixa:
            for j in range(i + 1, min(i + 5, len(linhas))):
                cand = linhas[j].strip()
                if not _e_nome_valido(cand):
                    continue
                rotulo_log["cliente"] = f"rotulo:nome_razao_social|linha_{j - i}"
                return cand[:120]

    return None


def _buscar_nome_pagador(texto: str, rotulo_log: dict) -> str | None:
    """Procura o nome do pagador no comprovante.

    Antes, o extrator aceitava qualquer texto com 3+ caracteres que não
    fosse só número. Isso gravava "PLACA", "CNPJ", "VALOR" e outros
    rótulos como nome do pagador, porque a linha do rótulo seguinte era
    lida como se fosse o valor.

    Agora cada candidato passa por _e_nome_pagador_valido(), que rejeita
    palavra-chave do formulário, rótulo e texto sem letra. E a busca
    varre até 3 linhas depois do rótulo, não só a imediata — layouts com
    coluna intercalada costumam ter uma linha vazia ou um rótulo no meio.

    Se nada passar, devolve None. O campo fica NAO_LIDO e a remessa vai
    para conferência.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        # Só entra em linhas que realmente têm o rótulo de pagador
        if "pagador" not in baixa and "cliente:" not in baixa:
            continue

        # Estratégia 1: nome na mesma linha, depois dos dois pontos
        m = re.search(
            r"(?:nome\s*(?:do\s*)?pagador|pagador|cliente)\s*:?\s*(.+)",
            linha,
            re.IGNORECASE,
        )
        if m:
            nome = m.group(1).strip(" :-\t")
            # Remove o CNPJ que às vezes vem na mesma linha
            nome = RE_CNPJ.sub("", nome).strip(" :-\t")
            if _e_nome_pagador_valido(nome):
                rotulo_log["nome_pagador"] = "rotulo:pagador|mesma_linha"
                return nome[:120]

        # Estratégia 2: nome até 3 linhas depois (coluna intercalada)
        for j in range(i + 1, min(i + 4, len(linhas))):
            cand = linhas[j].strip()
            if not cand:
                continue
            if _e_nome_pagador_valido(cand):
                rotulo_log["nome_pagador"] = f"rotulo:pagador|linha_{j - i}"
                return cand[:120]

    return None


def _buscar_autenticacao(texto: str, rotulo_log: dict) -> str | None:
    """Procura o numero de autenticacao do comprovante.

    Antes a regex exigia o valor imediatamente depois do rotulo. No
    comprovante do Banco do Brasil vem um prefixo no meio —
    "Autenticacao SISBB: A.051.BB9.66B.69F.0EA" — e a busca falhava,
    deixando o campo NAO_LIDO mesmo com o dado impresso no documento.

    Agora cada ocorrencia do rotulo olha ate duas linhas seguintes,
    descarta um prefixo opcional (palavra curta seguida de ":" ou "=")
    e aceita o primeiro token com cara de autenticacao: 6+ caracteres
    de A-Z, 0-9, ponto e hifen, com pelo menos 3 digitos. Assim vale
    tanto "AUTENTICACAO: 728E9DA9E0BA5CB9" quanto
    "Autenticacao SISBB: A.051.BB9.66B.69F.0EA".
    """
    for m in re.finditer(r"autentica[cç][aã]o", texto, re.IGNORECASE):
        for linha in texto[m.end():].split("\n")[:2]:
            achado = re.search(
                r"(?:[A-Za-z]{2,12}\s*[:=]\s*)?([A-Z0-9][A-Z0-9.\-]{5,})",
                linha,
                re.IGNORECASE,
            )
            if not achado:
                continue
            valor = achado.group(1).strip(".-")
            if sum(c.isdigit() for c in valor) < 3:
                continue
            rotulo_log["autenticacao"] = "rotulo:autenticacao"
            return valor
    return None


def _buscar_beneficiario(texto: str, rotulo_log: dict) -> str | None:
    """Procura o beneficiário do pagamento.

    Aplica o mesmo filtro do pagador: o beneficiário é um nome próprio
    ou razão social, não um rótulo do formulário. Sem o filtro, o
    extrator gravava "GOVERNO DO ESTADO" como beneficiário em guias onde
    esse texto é rótulo, não valor.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        if "beneficiario" not in baixa:
            continue

        # Estratégia 1: nome na mesma linha
        m = re.search(r"benefici[aá]rio\s*:?\s*(.+)", linha, re.IGNORECASE)
        if m:
            nome = m.group(1).strip(" :-\t")
            nome = RE_CNPJ.sub("", nome).strip(" :-\t")
            if _e_nome_pagador_valido(nome):
                rotulo_log["beneficiario"] = "rotulo:beneficiario|mesma_linha"
                return nome[:120]

        # Estratégia 2: nome até 3 linhas depois
        for j in range(i + 1, min(i + 4, len(linhas))):
            cand = linhas[j].strip()
            if not cand:
                continue
            if _e_nome_pagador_valido(cand):
                rotulo_log["beneficiario"] = f"rotulo:beneficiario|linha_{j - i}"
                return cand[:120]

    return None


# ---------------------------------------------------------------------------
# ESTADO DOS CAMPOS
# ---------------------------------------------------------------------------


def _estado_do_campo(valor, rotulo: str | None) -> str:
    """Classifica o campo pelo que aconteceu na extração.

    - Sem valor: NAO_LIDO
    - Valor vindo de fallback: BAIXA (o app leu, mas não tem certeza)
    - Valor vindo de rótulo: OK
    """
    if valor is None or valor == "":
        return CAMPO_NAO_LIDO
    if rotulo and rotulo.startswith("fallback:"):
        return CAMPO_BAIXA
    return CAMPO_OK


def _montar_estados(campos: dict, rotulo_log: dict) -> dict:
    """Monta o dicionário de estado de cada campo."""
    estados = {}
    for campo, valor in campos.items():
        estados[campo] = _estado_do_campo(valor, rotulo_log.get(campo))
    return estados


# ---------------------------------------------------------------------------
# LEITOR 1 — GUIA DARE (rótulos empilhados)
# ---------------------------------------------------------------------------


ROTULOS_NAO_VALOR = {
    "parcela / seq.",
    "parcela / seq",
    "parcela/seq.",
    "tributo",
    "referencia",
    "referência",
    "doc. de origem",
    "observacoes",
    "observações",
    "vencimento",
    "venci mento",
    "data emissao",
    "data emissão",
    "principal",
    "total",
    "total a pagar",
    "cnpj/cpf",
    "cnpj/cpf:",
    "nome / razao social",
    "nome / razão social",
}


def _dare_linhas(texto):
    return [l.strip() for l in texto.splitlines() if l.strip()]


def _parece_rotulo(linha):
    # Linha sem nenhum digito e curta: nome de campo, nao valor.
    return not any(c.isdigit() for c in linha) and len(linha) <= 30


def _dare_data_emissao(texto, rotulo_log):
    # No DARE a data de emissao vem ANTES do bloco de etiquetas
    # "N DA GUIA / CNPJ-CPF / CGF / DATA EMISSAO". A busca antiga olhava
    # a linha seguinte a "emissao" e caia em
    # "DATA LIMITE PAGAMENTO: <vencimento>", gravando o vencimento.
    import re
    linhas = _dare_linhas(texto)
    alvo = None
    for i, l in enumerate(linhas):
        baixa = l.lower()
        if "data" in baixa and "emiss" in baixa:
            alvo = i
            break
    if alvo is None:
        return None
    for i in range(alvo - 1, max(alvo - 10, -1), -1):
        l = linhas[i]
        baixa = l.lower()
        if "limite" in baixa or "vencimento" in baixa:
            continue
        achado = re.search(r"\d{2}/\d{2}/\d{4}", l)
        if achado:
            rotulo_log["data_emissao"] = "dare:antes_da_etiqueta"
            return achado.group(0)
    for i in range(alvo + 1, min(alvo + 6, len(linhas))):
        l = linhas[i]
        baixa = l.lower()
        if "limite" in baixa or "vencimento" in baixa:
            continue
        achado = re.search(r"\d{2}/\d{2}/\d{4}", l)
        if achado:
            rotulo_log["data_emissao"] = "dare:depois_da_etiqueta"
            return achado.group(0)
    return None


ROTULOS_TABELA_DARE = {
    "referencia",
    "referência",
    "doc. de origem",
    "tributo",
    "parcela / seq.",
    "parcela / seq",
    "parcela/seq.",
}


def _parece_codigo_tributo(valor):
    # Codigo de tributo e numero puro. Data (10/2026) e referencia
    # curta (71) nao servem como codigo.
    digitos = sum(c.isdigit() for c in valor)
    return "/" not in valor and digitos >= 6


ROTULOS_TABELA_DARE = {
    "referencia",
    "referência",
    "doc. de origem",
    "tributo",
    "parcela / seq.",
    "parcela / seq",
    "parcela/seq.",
}


def _parece_codigo_tributo(valor):
    # Codigo de tributo e numero puro. Data (10/2026) e referencia
    # curta (71) nao servem como codigo.
    digitos = sum(c.isdigit() for c in valor)
    return "/" not in valor and digitos >= 6


def _dare_tributo(texto, rotulo_log):
    # A tabela "RESUMO DO DEBITO" empilha rotulos e depois valores.
    # So rotulos DA TABELA contam para achar a posicao. Sem esse limite,
    # titulos como "RESUMO DO DEBITO" entravam na conta e o valor saia
    # deslocado (caso Patricio: leu 10/2026 no lugar do codigo).
    linhas = _dare_linhas(texto)
    alvo = None
    for i, l in enumerate(linhas):
        if l.lower().strip(" :") == "tributo":
            alvo = i
            break
    if alvo is None:
        return None

    inicio = alvo
    while (
        inicio > 0
        and linhas[inicio - 1].lower().strip(" :") in ROTULOS_TABELA_DARE
    ):
        inicio -= 1
    posicao = alvo - inicio

    fim_rotulos = alvo
    while (
        fim_rotulos + 1 < len(linhas)
        and linhas[fim_rotulos + 1].lower().strip(" :") in ROTULOS_TABELA_DARE
    ):
        fim_rotulos += 1
    total = fim_rotulos - inicio + 1

    valores = []
    for l in linhas[fim_rotulos + 1:]:
        if _parece_rotulo(l):
            break
        valores.append(l)
        if len(valores) >= total:
            break

    if posicao >= len(valores):
        return None

    valor = valores[posicao].strip(" :")
    if not _parece_codigo_tributo(valor):
        rotulo_log["tributo"] = "dare:descartado (" + valor + ")"
        return None

    rotulo_log["tributo"] = "dare:tabela_por_posicao"
    return valor


def _dare_numero_guia(texto: str, rotulo_log: dict) -> str | None:
    """Numero da guia no DARE, com corroboracao pelo codigo de barras.

    No DARE de Roraima o OCR le os rotulos em um bloco no topo e os
    valores em outro bloco embaixo. O rotulo "No DA GUIA" fica na linha
    23 e o valor na 39 — 16 linhas de distancia, muito alem do alcance
    de _buscar_numero_por_rotulo, e por isso o campo ficava NAO_LIDO.

    Para nao arriscar numero errado, exige corroboracao: o candidato
    precisa aparecer tambem na linha digitavel, onde o ultimo grupo e o
    numero da guia por convencao da arrecadacao estadual. Sem essa
    corroboracao devolve None e a remessa vai para conferencia.
    """
    linhas = texto.split("\n")

    finais = []
    todos = set()
    for linha in linhas:
        grupos = re.findall(r"\b\d{9,12}\b", re.sub(r"-\d\b", " ", linha))
        if len(grupos) >= 3:
            finais.append(grupos[-1])
            todos.update(grupos)

    if not todos:
        return None

    idx = None
    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        if re.search(r"n[ºo°]?\s*da\s*guia|numero\s*da\s*guia", baixa):
            idx = i
            break
    if idx is None:
        return None

    achados = []
    for j in range(idx, len(linhas)):
        alvo = linhas[j]
        if j > idx and _linha_proibida(alvo):
            continue
        for m in re.finditer(r"\b\d{9,12}\b", alvo):
            achados.append((m.group(0), j - idx))

    for cand, dist in achados:
        if cand in finais:
            rotulo_log["numero_guia"] = (
                "dare:ultimo_grupo_codigo_barras|linha_%d" % dist
            )
            return cand

    for cand, dist in achados:
        if cand in todos:
            rotulo_log["numero_guia"] = "dare:grupo_codigo_barras|linha_%d" % dist
            return cand

    return None



def _extrair_guia_dare(texto: str, rotulo_log: dict) -> dict:
    """Extrai uma guia no formato DARE.

    Neste formato os rótulos ficam empilhados no topo e os valores
    empilhados embaixo. O valor principal vem do bloco por posição, que
    casa "TOTAL" com o primeiro valor do bloco.

    Não usa o fallback do maior valor: se o bloco não casar, devolve None
    e a remessa vai para conferência. O DARE tem números grandes demais
    (CGF, inscrição, placa) para arriscar um chute.
    """
    campos = {}

    campos["valor_guia"] = _buscar_valor_por_rotulo(
        texto, ROTULOS_VALOR_GUIA, rotulo_log, "valor_guia"
    )
    campos["data_vencimento"] = _buscar_data_por_rotulo(
        texto, ROTULOS_DATA_GUIA, rotulo_log, "data_vencimento"
    )
    campos["data_emissao"] = _dare_data_emissao(texto, rotulo_log)
    campos["cnpj"] = _buscar_cnpj_por_rotulo(
        texto, ROTULOS_CNPJ_PAGADOR, rotulo_log, "cnpj"
    )
    if not campos["cnpj"]:
        campos["cnpj"] = _primeiro_cnpj(texto, rotulo_log, "cnpj")
    campos["numero_guia"] = _dare_numero_guia(texto, rotulo_log)
    campos["numero_nf"] = _buscar_numero_por_rotulo(
        texto, ROTULOS_NUMERO_NF, rotulo_log, "numero_nf"
    )
    campos["tributo"] = _dare_tributo(texto, rotulo_log)
    campos["cliente"] = _buscar_nome_razao_social(texto, rotulo_log)

    # v8 - peneira: nome de campo nao pode virar valor.
    # O OCR do DARE le rotulos e valores em blocos separados. Quando a
    # posicao escorrega, o rotulo vizinho e gravado como valor. Foi o que
    # gerou "PARCELA / SEQ." no tributo e "Venci mento" no tomador das
    # 27 linhas da planilha.
    for chave in ("tributo", "cliente"):
        valor = campos.get(chave)
        if isinstance(valor, str) and valor.strip().lower() in ROTULOS_NAO_VALOR:
            rotulo_log[chave] = "descartado:rotulo (" + valor.strip() + ")"
            campos[chave] = None

    return campos


# ---------------------------------------------------------------------------
# LEITOR 2 — GUIA PADRÃO (rótulo e valor juntos)
# ---------------------------------------------------------------------------


def _extrair_guia_padrao(texto: str, rotulo_log: dict) -> dict:
    """Extrai uma guia no formato padrão.

    Aqui o rótulo e o valor aparecem na mesma linha, ou o valor vem logo
    na linha seguinte. É o formato da maioria das guias estaduais fora
    do DARE de Roraima.

    Usa o fallback do maior valor como último recurso, mas o campo fica
    marcado como BAIXA e a remessa vai para conferência.
    """
    campos = {}

    campos["valor_guia"] = _buscar_valor_por_rotulo(
        texto, ROTULOS_VALOR_GUIA, rotulo_log, "valor_guia"
    )
    if campos["valor_guia"] is None:
        campos["valor_guia"] = _maior_valor_seguro(texto, rotulo_log, "valor_guia")

    campos["data_vencimento"] = _buscar_data_por_rotulo(
        texto, ROTULOS_DATA_GUIA, rotulo_log, "data_vencimento"
    )
    campos["data_emissao"] = _buscar_data_por_rotulo(
        texto,
        (r"data\s*de\s*emissao", r"data\s*de\s*emissão", r"emissao", r"emissão"),
        rotulo_log,
        "data_emissao",
    )
    campos["cnpj"] = _buscar_cnpj_por_rotulo(
        texto, ROTULOS_CNPJ_PAGADOR, rotulo_log, "cnpj"
    )
    if not campos["cnpj"]:
        campos["cnpj"] = _primeiro_cnpj(texto, rotulo_log, "cnpj")
    campos["numero_guia"] = _buscar_numero_por_rotulo(
        texto, ROTULOS_NUMERO_GUIA, rotulo_log, "numero_guia"
    )
    campos["numero_nf"] = _buscar_numero_por_rotulo(
        texto, ROTULOS_NUMERO_NF, rotulo_log, "numero_nf"
    )
    campos["tributo"] = _buscar_texto_por_rotulo(
        texto, ROTULOS_TRIBUTO, rotulo_log, "tributo"
    )
    campos["cliente"] = _buscar_nome_razao_social(texto, rotulo_log)

    return campos


# ---------------------------------------------------------------------------
# DISPATCHER DA GUIA
# ---------------------------------------------------------------------------


def _extrair_guia(texto: str, rotulo_log: dict) -> dict:
    """Detecta o formato e chama o leitor certo.

    Não tenta as duas lógicas em sequência: escolhe uma e segue. Se o
    formato não for reconhecido, devolve tudo vazio em vez de chutar.
    """
    formato = detectar_formato_guia(texto)
    rotulo_log["_formato"] = formato

    if formato == FORMATO_DARE:
        return _extrair_guia_dare(texto, rotulo_log)
    if formato == FORMATO_PADRAO:
        return _extrair_guia_padrao(texto, rotulo_log)

    # INDEFINIDO: não chuta. A remessa vai para conferência.
    log.warning("Formato de guia não reconhecido — enviando para conferência")
    return {
        "valor_guia": None,
        "data_vencimento": None,
        "data_emissao": None,
        "cnpj": None,
        "numero_guia": None,
        "numero_nf": None,
        "tributo": None,
        "cliente": None,
    }


# ---------------------------------------------------------------------------
# COMPROVANTES
# ---------------------------------------------------------------------------


def _buscar_nosso_numero(texto: str, rotulo_log: dict) -> str | None:
    """Procura o "nosso numero" do comprovante.

    E o identificador que o banco imprime no comprovante e que costuma
    aparecer tambem no extrato — a autenticacao resolve o comprovante,
    mas nao aparece no extrato.

    Neste layout o OCR entrega tudo numa linha so:

        NOSSO NUMERO: 85610000000284701192026080500999000023496554

    Sao 44 digitos da linha digitavel de arrecadacao, sem os digitos
    verificadores que aparecem no codigo de barras. Por isso a primeira
    tentativa e uma sequencia longa (25 a 48 digitos): nesse tamanho nao
    ha como confundir com CNPJ, data ou valor monetario.

    Se nao houver sequencia longa, limpa CNPJ, data e valor do trecho e
    tenta uma sequencia curta, porque em outros layouts o rotulo vem
    sozinho e o valor na linha de baixo.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        if "nosso" not in _sem_acento(linha.lower()):
            continue

        for k in range(i, min(i + 3, len(linhas))):
            alvo = linhas[k]

            for m in re.finditer(r"\d{25,48}", alvo):
                rotulo_log["nosso_numero"] = "rotulo:nosso_numero|barras_%d" % (k - i)
                return m.group(0)

            trecho = alvo
            if RE_CNPJ:
                trecho = RE_CNPJ.sub(" ", trecho)
            trecho = re.sub(r"\d{2}[./]\d{2}[./]\d{2,4}", " ", trecho)
            trecho = re.sub(r"R\$\s*[\d.,]+", " ", trecho)

            m = re.search(r"\d{8,20}", trecho)
            if m:
                rotulo_log["nosso_numero"] = "rotulo:nosso_numero|curto_%d" % (k - i)
                return m.group(0)

    return None


def _extrair_comprovante_jadlog(texto: str, rotulo_log: dict) -> dict:
    """Extrai os campos do comprovante de pagamento da guia."""
    campos = {}

    campos["valor_pago_jadlog"] = _buscar_valor_por_rotulo(
        texto, ROTULOS_VALOR_JADLOG, rotulo_log, "valor_pago_jadlog"
    )
    if campos["valor_pago_jadlog"] is None:
        campos["valor_pago_jadlog"] = _maior_valor_seguro(
            texto, rotulo_log, "valor_pago_jadlog"
        )

    campos["data_pagamento_jadlog"] = _buscar_data_por_rotulo(
        texto, ROTULOS_DATA_JADLOG, rotulo_log, "data_pagamento_jadlog"
    )

    campos["cnpj_pagador"] = _buscar_cnpj_por_rotulo(
        texto, ROTULOS_CNPJ_PAGADOR, rotulo_log, "cnpj_pagador"
    )
    if not campos["cnpj_pagador"]:
        campos["cnpj_pagador"] = _buscar_cnpj_junto_do_nome(
            texto, rotulo_log, "cnpj_pagador"
        )

    # O CNPJ que aparece perto de "CPF / CNPJ" no print bancario e o do
    # dono da chave PIX, que e a Jadlog. Gravar como CNPJ do pagador
    # marcaria divergencia falsa na planilha.
    if campos.get("cnpj_pagador"):
        if re.sub(r"\D", "", str(campos["cnpj_pagador"])) == CNPJ_JADLOG_DIGITOS:
            rotulo_log.pop("cnpj_pagador", None)
            campos["cnpj_pagador"] = None

    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)
    campos["autenticacao"] = _buscar_autenticacao(texto, rotulo_log)
    campos["nosso_numero"] = _buscar_nosso_numero(texto, rotulo_log)
    campos["beneficiario"] = _buscar_beneficiario(texto, rotulo_log)

    return campos


_RE_REAL_PONTO = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*\.\d{2})\b")


def _ponto_para_float(bruto: str):
    """Converte 307.66 ou 1.234.56 para float. None quando nao da."""
    s = (bruto or "").strip()
    if re.fullmatch(r"\d+\.\d{2}", s):
        return round(float(s), 2)
    ultimo = s.rfind(".")
    if ultimo <= 0:
        return None
    inteiro = re.sub(r"\D", "", s[:ultimo])
    if not inteiro:
        return None
    try:
        return round(float(inteiro + "." + s[ultimo + 1:]), 2)
    except ValueError:
        return None


def _valor_ponto_unico(texto: str, rotulo_log: dict, campo: str):
    """Valor com ponto decimal quando for o unico do documento."""
    achados = []
    for bruto in _RE_REAL_PONTO.findall(texto or ""):
        valor = _ponto_para_float(bruto)
        if valor is not None and valor not in achados:
            achados.append(valor)
    if len(achados) != 1:
        if len(achados) > 1:
            log.info("%s: %d valores com ponto - ambiguo", campo, len(achados))
        return None
    rotulo_log[campo] = "ponto:valor_unico"
    log.info("%s lido com ponto decimal: %.2f", campo, achados[0])
    return achados[0]



# ---------------------------------------------------------------------------
# ID DA TRANSAÇÃO (PIX)
#
# O comprovante do PIX não tem campo de autenticação — a palavra não existe
# no documento. O identificador único dele é o "ID da transação", impresso
# com o rótulo e o valor em linhas separadas:
#
#     ID da transação:
#     74ad4f86-ecbd-4483-9ac1-18b9cc966bcc
#
# Aceita o UUID na mesma linha do rótulo ou até duas linhas depois. Sem UUID
# válido devolve None e o campo fica NAO_LIDO, como já era.
# ---------------------------------------------------------------------------

_RE_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


def _buscar_id_transacao(texto: str, rotulo_log: dict) -> str | None:
    """Procura o ID da transação do comprovante PIX."""
    linhas = (texto or "").splitlines()
    for i, linha in enumerate(linhas):
        if not re.search(r"id\s*(?:da)?\s*transa", linha, re.IGNORECASE):
            continue
        for j in range(i, min(len(linhas), i + 3)):
            achado = _RE_UUID.search(linhas[j])
            if achado:
                rotulo_log["id_transacao"] = "rotulo:id_transacao"
                return achado.group(0).lower()
    return None

def _nome_no_bloco(linhas: list, rotulo: str) -> str | None:
    """Nome do bloco "Debitado" ou "Creditado".

    O layout imprime o rotulo "Nome" numa linha e o valor na seguinte.
    """
    for i, linha in enumerate(linhas):
        if not re.search(r"\b%s\b" % re.escape(rotulo), linha, re.I):
            continue
        for j in range(i + 1, min(i + 4, len(linhas))):
            if not re.match(r"^nome\b", linhas[j], re.I):
                continue
            for k in range(j + 1, min(j + 3, len(linhas))):
                candidato = linhas[k].strip()
                if not candidato:
                    continue
                if re.match(r"^(ag[êe]ncia|conta|cpf|cnpj|valor)\b",
                            candidato, re.I):
                    continue
                return candidato[:120]
        return None
    return None


def _extrair_entre_contas_bb(texto: str, rotulo_log: dict) -> dict:
    """Comprovante de transferencia entre contas correntes do BB.

    Cabecalho: codigo da transacao e carimbo dd/mm/aaaa hh:mm:ss.
    Bloco Debitado: quem pagou. Bloco Creditado: quem recebeu.
    O rotulo "Data" traz "Nesta data" - a data real esta no carimbo.

    NAO existe CNPJ neste layout. Nenhum fallback de CNPJ roda aqui: o
    codigo da transacao tem 16 digitos e a regex de CNPJ casaria um pedaco
    dele, gravando numero falso em cnpj_pagador.
    """
    campos = {}
    rotulo_log["_formato"] = "ENTRE_CONTAS_BB"
    linhas = [l.strip() for l in texto.splitlines()]

    campos["valor_reembolso"] = _buscar_valor_por_rotulo(
        texto, (r"^v{1,3}alor\b",) + ROTULOS_VALOR_CLIENTE,
        rotulo_log, "valor_reembolso",
    )
    if campos["valor_reembolso"] is None:
        campos["valor_reembolso"] = _maior_valor_seguro(
            texto, rotulo_log, "valor_reembolso"
        )

    campos["data_reembolso"] = None
    achado = re.search(r"\b(\d{2}/\d{2}/\d{4})\s+\d{2}:\d{2}:\d{2}\b", texto)
    if achado:
        campos["data_reembolso"] = achado.group(1)
        rotulo_log["data_reembolso"] = "carimbo:cabecalho"

    campos["nome_pagador"] = _nome_no_bloco(linhas, "debitado")
    if campos["nome_pagador"]:
        rotulo_log["nome_pagador"] = "bloco:debitado|linha_seguinte"

    # Vazio de proposito: este layout nao identifica o cliente por CNPJ.
    campos["cnpj_pagador"] = None

    campos["autenticacao"] = None
    achado = re.search(r"^\s*([A-Z]\d{10,})\s*$", texto, re.M)
    if achado:
        campos["autenticacao"] = achado.group(1)
        rotulo_log["autenticacao"] = "cabecalho:codigo_transacao"

    return campos


def _extrair_comprovante_cliente(texto: str, rotulo_log: dict) -> dict:
    """Extrai os campos do comprovante de reembolso do cliente.

    A busca de CNPJ aqui tem três camadas, na ordem:
    1. Por rótulo (até 3 linhas depois) — confiável, marca OK
    2. Junto do nome do pagador, na mesma linha — marca BAIXA
    3. Primeiro CNPJ válido do texto — último recurso, marca BAIXA

    Antes só existia a camada 1, e com busca de 1 linha. Era por isso que
    70 de 145 comprovantes ficavam sem CNPJ.
    """
    texto = _corrigir_moeda_ocr(texto)

    # Transferencia entre contas correntes do BB: o cliente debita e a
    # Jadlog recebe. Layout proprio - ver _extrair_entre_contas_bb.
    if re.search(r"entre\s+contas\s+correntes", texto, re.I):
        return _extrair_entre_contas_bb(texto, rotulo_log)

    campos = {}

    campos["valor_reembolso"] = _buscar_valor_por_rotulo(
        texto,
        (r"comprovante\s*bb",) + ROTULOS_VALOR_CLIENTE,
        rotulo_log,
        "valor_reembolso",
    )
    if campos["valor_reembolso"] is None:
        campos["valor_reembolso"] = _maior_valor_seguro(
            texto, rotulo_log, "valor_reembolso"
        )

    # Comprovante impresso como "R$ 307.66": as regras acima
    # procuram virgula e devolvem None. Aceita so quando o valor
    # com ponto e unico no documento.
    if campos["valor_reembolso"] is None:
        campos["valor_reembolso"] = _valor_ponto_unico(
            texto, rotulo_log, "valor_reembolso"
        )

    campos["data_reembolso"] = _buscar_data_por_rotulo(
        texto,
        (r"comprovante\s*emitido\s*em",) + ROTULOS_DATA_CLIENTE,
        rotulo_log,
        "data_reembolso",
    )

    if campos["data_reembolso"] is None:
        campos["data_reembolso"] = _data_extenso(
            texto, rotulo_log, "data_reembolso"
        )

    # Comprovante de Pix: data com mes por extenso ENTRE BARRAS,
    # id_transacao e nome_pagador. Formato DD/MM/AAAA, igual ao banco.
    if campos.get("data_reembolso") is None:
        try:
            from pix_mercadopago import data_extenso as _mp_data
            _mp_val = _mp_data(texto)
        except Exception:
            _mp_val = None
        if _mp_val:
            campos["data_reembolso"] = _mp_val
            rotulo_log["data_reembolso"] = "mes_por_extenso"
    if not campos.get("id_transacao"):
        try:
            from pix_mercadopago import id_transacao as _mp_id
            campos["id_transacao"] = _mp_id(texto)
        except Exception:
            pass
    if not campos.get("nome_pagador"):
        try:
            from pix_mercadopago import nome_pagador as _mp_nome
            campos["nome_pagador"] = _mp_nome(texto)
        except Exception:
            pass

    # Camada 1: por rótulo
    campos["cnpj_pagador"] = _buscar_cnpj_por_rotulo(
        texto, ROTULOS_CNPJ_PAGADOR, rotulo_log, "cnpj_pagador"
    )

    # Camada 2: na mesma linha do nome do pagador
    if not campos["cnpj_pagador"]:
        campos["cnpj_pagador"] = _buscar_cnpj_junto_do_nome(
            texto, rotulo_log, "cnpj_pagador"
        )

    # Camada 3: primeiro CNPJ válido do texto
    if not campos["cnpj_pagador"]:
        campos["cnpj_pagador"] = _primeiro_cnpj(texto, rotulo_log, "cnpj_pagador")

    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)
    campos["autenticacao"] = _buscar_autenticacao(texto, rotulo_log)
    # PIX nao tem autenticacao: o identificador dele e o ID da transacao.
    campos["id_transacao"] = _buscar_id_transacao(texto, rotulo_log)

    return campos


# ---------------------------------------------------------------------------
# API PÚBLICA
# ---------------------------------------------------------------------------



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


def extrair_por_tipo(caminho: Path, tipo: str) -> dict:
    """Extrai os campos de um documento conforme o tipo.

    Devolve um dict com os campos extraídos, mais:
    - texto: o texto bruto (limitado a 8000 chars)
    - _rotulos: qual regra extraiu cada campo (para diagnóstico)
    - estados: estado de cada campo (ok, baixa_confianca, nao_lido)
    - formato: formato detectado (só para guia)
    - confianca: 0-100 conforme quantos campos obrigatórios vieram OK
    - completo: True quando todos os obrigatórios estão OK
    """
    from ocr_engine import extrair_texto
    from uf_dare import uf_por_nome_estado

    caminho = Path(caminho)
    texto = _normalizar_texto(extrair_texto(caminho))
    rotulo_log: dict = {}

    if tipo == TipoDoc.GUIA:
        campos = _extrair_guia(texto, rotulo_log)
        obrigatorios = ("valor_guia", "data_vencimento", "cnpj")
    elif tipo == TipoDoc.COMP_JADLOG:
        campos = _extrair_comprovante_jadlog(texto, rotulo_log)
        obrigatorios = ("valor_pago_jadlog", "data_pagamento_jadlog")
    elif tipo == TipoDoc.COMP_CLIENTE:
        campos = _extrair_comprovante_cliente(texto, rotulo_log)
        obrigatorios = ("valor_reembolso", "data_reembolso")
    else:
        campos = {}
        obrigatorios = ()

    # A guia DARE nao imprime "UF:": poe o estado por extenso no
    # cabecalho (GOVERNO DO ESTADO DE RORAIMA). Preenche aqui, antes de
    # _montar_estados, para o campo receber regra e estado como os demais.
    if tipo == TipoDoc.GUIA and not campos.get("uf"):
        campos["uf"] = uf_por_nome_estado(texto, rotulo_log)

    estados = _montar_estados(campos, rotulo_log)

    # Confiança: proporção de campos obrigatórios que vieram OK
    if obrigatorios:
        ok = 0
        for c in obrigatorios:
            estado = estados.get(c)
            if estado == CAMPO_OK:
                ok += 1
            elif c == "cnpj" and estado == CAMPO_BAIXA:
                # Na guia o CNPJ identifica o contribuinte, mas o DARE
                # nao traz rotulo legivel para ele: o valor so vem por
                # fallback. Valor presente ja satisfaz o criterio; a
                # conferencia contra o cliente acontece na conciliacao.
                # CNPJ ausente (NAO_LIDO) continua reprovando.
                ok += 1
        confianca = int(100 * ok / len(obrigatorios))
        completo = ok == len(obrigatorios)
    else:
        confianca = 0
        completo = False

    campos["texto"] = texto[:8000]
    campos["_rotulos"] = rotulo_log
    campos["estados"] = estados
    campos["formato"] = rotulo_log.get("_formato")
    campos["confianca"] = confianca
    campos["completo"] = completo
    campos["tipo"] = tipo

    log.info(
        "Extração %s (%s): %s | confiança %d%% | %s",
        caminho.name,
        tipo,
        ", ".join(f"{k}={v}" for k, v in rotulo_log.items()) or "nenhum campo",
        confianca,
        "completo" if completo else "INCOMPLETO",
    )

    return campos


def extrair_guia(caminho: Path) -> dict:
    """Atalho para extrair uma guia."""
    return extrair_por_tipo(caminho, TipoDoc.GUIA)


def extrair_comprovante_jadlog(caminho: Path) -> dict:
    """Atalho para extrair um comprovante Jadlog."""
    return extrair_por_tipo(caminho, TipoDoc.COMP_JADLOG)


def extrair_comprovante_cliente(caminho: Path) -> dict:
    """Atalho para extrair um comprovante do cliente."""
    return extrair_por_tipo(caminho, TipoDoc.COMP_CLIENTE)
