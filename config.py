"""Configuração central do sistema. Ajuste aqui, não nos módulos.

O QUE MUDOU NESTA VERSÃO
1. STATUS INCOMPLETA
A remessa que foi lida mas tem campo faltando precisa de um status
próprio. Antes ela caía em AGUARDANDO_REEMBOLSO e se confundia com a
espera normal do cliente pagar. Agora tem INCOMPLETA.

2. CONSTANTES DE CONFERÊNCIA
CAMPO_OK, CAMPO_BAIXA e CAMPO_NAO_LIDO dizem o estado de cada campo
extraído. O app nunca chuta: se não leu, diz que não leu.

3. FORMATOS DE GUIA
FORMATO_DARE, FORMATO_PADRAO e FORMATO_INDEFINIDO. O detector escolhe
um antes de extrair, e cada formato tem o seu leitor próprio.

4. CAMPOS OBRIGATÓRIOS E NOMES
CAMPOS_OBRIGATORIOS diz o que cada tipo de documento precisa ter para
fechar. NOMES_CAMPOS traduz a chave técnica para o rótulo da tela.

5. PENDÊNCIAS DA ABA REVISAR
PEND_CAMPO, PEND_DIVERGENCIA, PEND_DOCUMENTO e PEND_CONCILIACAO são os
quatro tipos de problema que a tela mostra. STATUS_EM_REVISAO lista os
status que entram na fila.
"""

import os
from pathlib import Path

# ---------- Caminhos base ----------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
REEMBOLSOS_DIR = DATA_DIR / "Reembolsos"
LOGS_DIR = Path(os.environ.get(
    'REEMBOLSOS_LOGSDIR',
    Path(os.environ.get('LOCALAPPDATA', str(Path.home())))
    / 'reembolsos-jadlog' / 'logs',
)).expanduser()
LOGS_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "reembolsos.db"

# ---------- Exportação ----------
PASTA_EXPORTACAO = DATA_DIR / "exportacoes"

for pasta in (DATA_DIR, REEMBOLSOS_DIR, LOGS_DIR, PASTA_EXPORTACAO):
    pasta.mkdir(parents=True, exist_ok=True)

# ---------- Outlook ----------
PASTA_OUTLOOK_PADRAO = "REEMBOLSO"
PASTA_OUTLOOK = PASTA_OUTLOOK_PADRAO

# ---------- Destino dos anexos ----------
# Pasta raiz onde os anexos serão salvos. Cada remessa vira uma subpasta.
# Pode ser sobrescrita em tempo de execução pelo usuário.
PASTA_ANEXOS_PADRAO = REEMBOLSOS_DIR

ASSUNTO_PREFIXO = "REEMBOLSO DE RETENÇÃO FISCAL"
REGEX_REMESSA = r"REEMBOLSO\s+DE\s+RETEN[ÇC][ÃA]O\s+FISCAL\s*[-–:]\s*(\d{10,20})"

# ---------- OCR ----------
# Tesseract portátil: procura na pasta do projeto, na pasta pai e no sistema.
# A variável de ambiente TESSERACT_CMD, se definida, tem prioridade sobre tudo.
_TESSERACT_CANDIDATOS = [
    BASE_DIR / "tesseract" / "tesseract.exe",
    BASE_DIR / "Tesseract-OCR" / "tesseract.exe",
    BASE_DIR.parent / "tesseract" / "tesseract.exe",
    BASE_DIR.parent / "Tesseract-OCR" / "tesseract.exe",
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
]

TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
if not TESSERACT_CMD:
    for _cand in _TESSERACT_CANDIDATOS:
        if _cand.is_file():
            TESSERACT_CMD = str(_cand)
            break
    else:
        TESSERACT_CMD = str(_TESSERACT_CANDIDATOS[0])

# Pasta tessdata ao lado do executável (necessária para o Tesseract portátil)
TESSDATA_DIR = str(Path(TESSERACT_CMD).parent / "tessdata")

TESSERACT_LANG = "por"
OCR_DPI = 300
OCR_MIN_CHARS_PDF = 80
OCR_CACHE_MAX = 500

# ---------- Performance / volume ----------
WORKER_THREADS = 4
BATCH_SIZE = 50
EMAIL_MAX_AGE_DAYS = 120

# ---------- Conciliação ----------
TOLERANCIA_VALOR = 0.01
SCORE_PESOS = {"valor": 40, "cnpj": 25, "cliente": 15, "nf": 10, "data": 10}
SCORE_CONCILIADO = 100
SCORE_REVISAO = 80
FUZZY_CLIENTE_MIN = 85
FUZZY_COLUNA_MIN = 80
MAX_COMBINACOES = 500

# ---------- Prazos ----------
PRAZO_RAPIDO = 5
PRAZO_NORMAL = 15


class Status:
    AGUARDANDO = "AGUARDANDO_REEMBOLSO"
    INCOMPLETA = "INCOMPLETA"
    CONFERIDO = "CONFERIDO"
    REVISAO = "REVISAO_MANUAL"
    DIV_CNPJ = "DIVERGENCIA_CNPJ"
    DIV_NF = "DIVERGENCIA_NF"
    DIV_VALOR = "DIVERGENCIA_VALOR"
    DIV_DATA = "DIVERGENCIA_DATA"
    AGRUPADO = "PAGAMENTO_AGRUPADO"
    AGRUPADO_CONF = "PAGAMENTO_AGRUPADO_CONFERIDO"
    DUPLICADO = "DUPLICADO"


class TipoDoc:
    GUIA = "GUIA_FISCAL"
    COMP_JADLOG = "COMPROVANTE_JADLOG"
    COMP_CLIENTE = "COMPROVANTE_REEMBOLSO"
    PLANILHA = "PLANILHA_CLIENTE"
    DESCONHECIDO = "DOCUMENTO_DESCONHECIDO"


# ---------- Conferência ----------
# Estado de cada campo extraído. O app nunca chuta: se não leu, diz que
# não leu. A remessa com campo diferente de OK vai para conferência.
CAMPO_OK = "ok"
CAMPO_BAIXA = "baixa_confianca"
CAMPO_NAO_LIDO = "nao_lido"

# Formatos de guia reconhecidos. O detector escolhe um antes de extrair,
# e cada formato tem o seu próprio leitor.
FORMATO_DARE = "DARE"
FORMATO_PADRAO = "PADRAO"
FORMATO_INDEFINIDO = "INDEFINIDO"

# Campos obrigatórios por tipo de documento. Se algum faltar, a remessa
# fica INCOMPLETA e aparece na tela de conferência.
CAMPOS_OBRIGATORIOS = {
    TipoDoc.GUIA: ("valor_guia", "data_vencimento"),
    TipoDoc.COMP_JADLOG: ("valor_pago_jadlog", "data_pagamento_jadlog"),
    TipoDoc.COMP_CLIENTE: ("valor_reembolso", "data_reembolso"),
}

# Nomes legíveis dos campos, para a tela de conferência.
NOMES_CAMPOS = {
    "valor_guia": "Valor da guia",
    "data_vencimento": "Vencimento",
    "data_emissao": "Emissão",
    "cnpj": "CNPJ",
    "numero_guia": "Nº da guia",
    "numero_nf": "Nº da NF",
    "tributo": "Tributo",
    "cliente": "Cliente",
    "valor_pago_jadlog": "Valor pago pela Jadlog",
    "data_pagamento_jadlog": "Data do pagamento",
    "cnpj_pagador": "CNPJ do pagador",
    "nome_pagador": "Nome do pagador",
    "autenticacao": "Autenticação",
    "beneficiario": "Beneficiário",
    "valor_reembolso": "Valor do reembolso",
    "data_reembolso": "Data do reembolso",
}


# ---------- Pendências (aba Revisar) ----------
# Os quatro tipos de problema que a tela mostra. Uma remessa com dois
# problemas aparece em duas linhas, e o usuário filtra por tipo.
PEND_CAMPO = "CAMPO"
PEND_DIVERGENCIA = "DIVERGENCIA"
PEND_DOCUMENTO = "DOCUMENTO"
PEND_CONCILIACAO = "CONCILIACAO"

# Status que entram na fila de revisão. Remessa CONFERIDO não aparece.
STATUS_EM_REVISAO = (
    Status.INCOMPLETA,
    Status.REVISAO,
    Status.DIV_CNPJ,
    Status.DIV_NF,
    Status.DIV_VALOR,
    Status.DIV_DATA,
    Status.AGRUPADO,
    Status.DUPLICADO,
)

# Documentos que cada remessa precisa ter para fechar.
# (chave no banco, tipo do documento, rótulo para a tela)
DOCUMENTOS_OBRIGATORIOS = (
    ("caminho_guia", TipoDoc.GUIA, "Guia fiscal"),
    ("caminho_comp_jadlog", TipoDoc.COMP_JADLOG, "Comprovante Jadlog"),
    ("caminho_comp_cliente", TipoDoc.COMP_CLIENTE, "Comprovante do cliente"),
)


# ---------- Layout aprendido ----------
# Confiança mínima para gravar um layout no cache. Documento de tipo
# duvidoso não contamina os próximos.
CONFIANCA_MINIMA_LAYOUT = 85.0

# Extensões que o pipeline ignora ao varrer a pasta da remessa.
EXT_IGNORAR = {".db", ".log", ".tmp", ".ini", ".json"}
