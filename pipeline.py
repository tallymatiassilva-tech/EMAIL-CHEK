"""Orquestração do processamento de remessas.

FLUXO EM QUATRO ETAPAS
1. LER      cada documento da pasta é classificado e extraído.
2. CONFERIR os campos obrigatórios de cada tipo são checados, e a
            presença da guia fiscal é exigida.
3. DECIDIR  se algum campo não está OK, ou se não há guia, a remessa fica
            INCOMPLETA e vai para a tela de conferência.
4. GRAVAR   só a remessa completa segue para a conciliação normal.

CNPJ É SOMENTE LEITURA
O CNPJ da guia e o do comprovante são extraídos, gravados e exibidos na
planilha. Nada mais. Ele NÃO gera pendência, NÃO entra na aba de
divergências, NÃO bloqueia a remessa e NÃO muda o status.
O campo cnpj_divergente continua sendo calculado e gravado, porque a
planilha mostra SIM / NAO / NAO LIDO na coluna CNPJ Divergente. Mas é
informação de leitura, não critério de validação.

O QUE MUDOU NESTA VERSÃO (v6)
1. CNPJ SAIU DA FILA DE REVISÃO (v6)
Na v5, remover "cnpj" de CAMPOS_OBRIGATORIOS não bastava: a função
_pendencias_de_campo montava a fila percorrendo TODOS os campos
gravados em campos_estado, sem consultar a lista de obrigatórios. Por
isso 953 pendências de CAMPO continuavam aparecendo, mesmo com o CNPJ
já tratado como informativo.
Agora existe CAMPOS_COM_PENDENCIA, derivada de CAMPOS_OBRIGATORIOS.
Só campo obrigatório de algum tipo entra na fila. CNPJ, nome_pagador,
autenticacao e qualquer outro campo informativo seguem gravados e
visíveis na tela, mas não geram pendência.

2. GUIA AUSENTE REPROVA A REMESSA (v5)
conferir_remessa() exige a presença da guia fiscal. Sem guia legível a
remessa fica INCOMPLETA. Antes, pasta sem guia passava como "completa"
porque não havia campo obrigatório para reprovar.

3. LOTE NÃO VARREDURA PASTAS DO PROJETO (v5)
IGNORAR_PASTAS filtra por nome conhecido e _tem_documentos() exige
conteúdo real (PDF, imagem ou planilha). Apontar a raiz para a pasta do
projeto não grava mais .git, .venv, logs ou Tesseract-OCR como remessa.

O QUE ESTE MÓDULO MANTÉM
Leitura da pasta, extração, conferência, montagem do registro, gravação,
conciliação, correção manual e os coletores de pendência.
"""

import json
import re
from datetime import datetime
from pathlib import Path

import database as db
import layout_cache
from config import (
    CAMPO_BAIXA,
    CAMPO_NAO_LIDO,
    CAMPO_OK,
    CAMPOS_OBRIGATORIOS,
    CONFIANCA_MINIMA_LAYOUT,
    DOCUMENTOS_OBRIGATORIOS,
    EXT_IGNORAR,
    NOMES_CAMPOS,
    PEND_CAMPO,
    PEND_CONCILIACAO,
    PEND_DIVERGENCIA,
    PEND_DOCUMENTO,
    STATUS_EM_REVISAO,
    TOLERANCIA_VALOR,
    Status,
    TipoDoc,
)
from document_classifier import classificar
from log_manager import get_logger
from pdf_reader import extrair_por_tipo

# Comparacao de data tolerante: aceita DD/MM/YYYY e ISO.
# As datas ficam gravadas como texto DD/MM/YYYY, o que faz "05/01/2027"
# aparecer como MENOR que "20/12/2026" numa comparacao de string.
def _dt(valor):
    """datetime de um valor de data, ou None."""
    if not valor:
        return None
    s = str(valor).strip()
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], fmt)
        except ValueError:
            continue
    return None


log = get_logger("pipeline")

# Gravacao de layout desligada: o acervo crescia sem efeito pratico, porque
# buscar_layout nao tem chamador na extracao e a classificacao nao mudou em
# 182 documentos avaliados. Para religar, troque para True.
APRENDER_LAYOUT = False

EXT_TEXTO = {".pdf", ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp"}
EXT_PLANILHA = {".xlsx", ".xls", ".csv"}

# v5 — pastas que nunca são remessa, por nome conhecido.
IGNORAR_PASTAS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "data",
    "logs",
    "ui",
    "Tesseract-OCR",
    "backup",
    "exportacoes",
    ".idea",
    ".vscode",
    ".pytest_cache",
}

# Gravidade dos estados, para resolver conflito entre documentos.
# Quanto maior, mais grave. O mais grave vence.
GRAVIDADE_ESTADO = {
    CAMPO_OK: 0,
    CAMPO_BAIXA: 1,
    CAMPO_NAO_LIDO: 2,
}

# v6 — só campos obrigatórios de algum tipo geram pendência.
# CNPJ e demais campos informativos ficam fora da fila de revisão.
CAMPOS_COM_PENDENCIA = {
    campo for campos in CAMPOS_OBRIGATORIOS.values() for campo in campos
}


# ---------------------------------------------------------------------------
# LEITURA DA PASTA
# ---------------------------------------------------------------------------
def _listar_documentos(pasta: Path) -> list[Path]:
    # Lista os documentos da pasta, ignorando lixo, ocultos e duplicatas.
    # Compara CONTEUDO (tamanho + hash), nunca o nome: arquivos de nome
    # parecido com conteudo diferente, como pagina 1 e pagina 2 de um
    # comprovante, sao preservados.
    import hashlib

    if not pasta.is_dir():
        return []

    candidatos = []
    for item in sorted(pasta.iterdir()):
        if not item.is_file():
            continue
        if item.name.startswith(".") or item.name.startswith("~$"):
            continue
        if item.suffix.lower() in EXT_IGNORAR:
            continue
        candidatos.append(item)

    arquivos = []
    vistos = {}
    for item in candidatos:
        try:
            chave = (
                item.stat().st_size,
                hashlib.sha256(item.read_bytes()).hexdigest(),
            )
        except OSError as e:
            log.warning("Nao consegui ler %s: %s", item.name, e)
            arquivos.append(item)
            continue

        if chave in vistos:
            log.info(
                "Duplicata ignorada em %s: %s (igual a %s)",
                pasta.name, item.name, vistos[chave],
            )
            continue

        vistos[chave] = item.name
        arquivos.append(item)

    return arquivos


def _separar_por_tipo(documentos: list[Path]) -> dict:
    """Classifica cada documento e agrupa por tipo."""
    grupos = {
        TipoDoc.GUIA: [],
        TipoDoc.COMP_JADLOG: [],
        TipoDoc.COMP_CLIENTE: [],
        TipoDoc.PLANILHA: [],
        TipoDoc.DESCONHECIDO: [],
    }
    for caminho in documentos:
        try:
            tipo, confianca = classificar(caminho)
        except Exception as e:
            log.error("Falha ao classificar %s: %s", caminho.name, e)
            tipo, confianca = TipoDoc.DESCONHECIDO, 0.0
        grupos.setdefault(tipo, []).append(
            {"caminho": caminho, "tipo": tipo, "confianca": confianca}
        )
    return grupos


# ---------------------------------------------------------------------------
# EXTRAÇÃO
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# DATA DO REEMBOLSO: RESGATE POR DATA UNICA
#
# Comprovantes de nome numerico (3705961.pdf, 3699059.pdf) trazem a data
# solta no texto, sem rotulo. O extrator busca por rotulo e devolve NAO_LIDO
# mesmo com a data legivel.
#
# Uma unica data no documento nao e ambigua. Com duas ou mais, continua
# NAO_LIDO, porque existe duvida real sobre qual usar.
#
# Mesma regra ja aplicada ao CNPJ da guia e ao valor por fallback: apontar
# pendencia somente quando o dado esta ilegivel ou ambiguo.
# ---------------------------------------------------------------------------

_RE_DATA_UNICA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")


def _datas_do_texto(texto: str) -> list:
    """Lista as datas validas e distintas do texto, em ordem de aparição."""
    vistas = []
    for dia, mes, ano in _RE_DATA_UNICA.findall(texto or ""):
        d, m, a = int(dia), int(mes), int(ano)
        if a < 100:
            a += 2000
        if not (1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100):
            continue
        normal = "%02d/%02d/%d" % (d, m, a)
        if normal not in vistas:
            vistas.append(normal)
    return vistas


def _resgatar_data_unica(tipo, dados: dict) -> dict:
    """Preenche data_reembolso quando o texto traz uma unica data valida."""
    if tipo != TipoDoc.COMP_CLIENTE:
        return dados
    if not isinstance(dados, dict):
        return dados
    if dados.get("data_reembolso"):
        return dados
    estados = dados.get("estados")
    if not isinstance(estados, dict):
        estados = {}
    if estados.get("data_reembolso") == CAMPO_OK:
        return dados

    datas = _datas_do_texto(dados.get("texto") or "")
    if len(datas) != 1:
        if len(datas) > 1:
            log.info(
                "Comprovante com %d datas distintas: data do reembolso "
                "continua pendente (%s)",
                len(datas), ", ".join(datas[:4]),
            )
        return dados

    dados["data_reembolso"] = datas[0]
    estados["data_reembolso"] = CAMPO_OK
    dados["estados"] = estados
    log.info(
        "Data do reembolso resgatada do texto (unica data): %s", datas[0],
    )
    return dados



# ---------------------------------------------------------------------------
# RESGATE DE VENCIMENTO E DE VALOR COM PONTO DECIMAL
#
# 1. VENCIMENTO: guias do DARE RR chegam com o rotulo quebrado pelo OCR
#    ("Venci mento"). A data esta no texto, mas a busca por rotulo nao casa.
#    Se a guia nao tem data_vencimento e o texto traz a palavra vencimento,
#    usa a maior data do documento - que nesses casos e o proprio
#    vencimento (as outras sao emissao e referencia).
#
# 2. VALOR: a familia 181705 traz "R$ 307.66", com ponto decimal. O
#    extrator espera virgula e devolve nao lido. O valor so e aceito se
#    corroborar o pago pela Jadlog ou o valor da guia.
# ---------------------------------------------------------------------------

_RE_VENC = re.compile(r"venci\s*mento", re.IGNORECASE)
_RE_DATA_BR = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
_RE_REAL_PONTO = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*\.\d{2})")


def _datas_br(texto):
    """Datas validas e distintas do texto, em ordem de aparicao."""
    vistas = []
    for dia, mes, ano in _RE_DATA_BR.findall(texto or ""):
        d, m, a = int(dia), int(mes), int(ano)
        if a < 100:
            a += 2000
        if not (1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100):
            continue
        normal = "%02d/%02d/%d" % (d, m, a)
        if normal not in vistas:
            vistas.append(normal)
    return vistas


def _real_para_float(bruto):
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


def _resgatar_vencimento(doc):
    """Preenche data_vencimento quando o rotulo veio partido."""
    if doc.get("tipo") != TipoDoc.GUIA:
        return False
    campos = doc.get("campos") or {}
    estados = doc.get("estados") or {}
    if campos.get("data_vencimento"):
        return False
    texto = campos.get("texto") or ""
    if not texto or not _RE_VENC.search(texto):
        return False
    datas = _datas_br(texto)
    if not datas:
        return False
    escolhida = max(datas, key=lambda d: (d[6:], d[3:5], d[:2]))
    campos["data_vencimento"] = escolhida
    estados["data_vencimento"] = CAMPO_OK
    log.info(
        "Vencimento resgatado do rotulo partido: %s (datas no texto: %s)",
        escolhida, ", ".join(datas),
    )
    return True


def _resgatar_valor_ponto(doc, referencias):
    """Preenche valor_reembolso impresso como R$ 307.66."""
    if doc.get("tipo") != TipoDoc.COMP_CLIENTE:
        return False
    campos = doc.get("campos") or {}
    estados = doc.get("estados") or {}
    if campos.get("valor_reembolso"):
        return False
    if estados.get("valor_reembolso") == CAMPO_OK:
        return False
    texto = campos.get("texto") or ""
    if not texto:
        return False
    for bruto in _RE_REAL_PONTO.findall(texto):
        valor = _real_para_float(bruto)
        if valor is None:
            continue
        if _corrobora(valor, referencias):
            campos["valor_reembolso"] = valor
            estados["valor_reembolso"] = CAMPO_OK
            log.info(
                "Valor resgatado em formato com ponto: R$ %s -> %.2f",
                bruto, valor,
            )
            return True
    return False


def _resgatar_campos(documentos):
    """Aplica os resgates que dependem do texto bruto."""
    referencias = _referencias_valor(documentos)
    for doc in documentos:
        if doc.get("erro"):
            continue
        _resgatar_vencimento(doc)
        _resgatar_valor_ponto(doc, referencias)



def _extrair_documento(item: dict) -> dict:
    """Extrai os campos de um documento já classificado."""
    caminho = item["caminho"]
    tipo = item["tipo"]
    try:
        dados = extrair_por_tipo(caminho, tipo)
    except Exception as e:
        log.error("Falha ao extrair %s: %s", caminho.name, e)
        return {
            "caminho": caminho,
            "tipo": tipo,
            "confianca": 0.0,
            "campos": {},
            "estados": {},
            "completo": False,
            "erro": str(e),
        }
    dados = _resgatar_data_unica(tipo, dados)

    return {
        "caminho": caminho,
        "tipo": tipo,
        "confianca": item["confianca"],
        "campos": dados,
        "estados": dados.get("estados", {}),
        "completo": dados.get("completo", False),
        "formato": dados.get("formato"),
        "erro": None,
    }


def _aprender_layout(documento: dict) -> None:
    """Grava o layout aprendido, se a classificação foi confiável."""
    if documento["tipo"] == TipoDoc.DESCONHECIDO:
        return
    if documento["confianca"] < CONFIANCA_MINIMA_LAYOUT:
        return
    dados = documento["campos"]
    texto = dados.get("texto", "")
    if not texto:
        return
    try:
        layout_cache.gravar_layout(
            documento["tipo"],
            texto,
            dados,
            dados.get("_rotulos", {}),
            confianca=documento["confianca"],
        )
    except Exception as e:
        log.warning("Falha ao gravar layout de %s: %s", documento["caminho"].name, e)


# ---------------------------------------------------------------------------
# CONFERÊNCIA
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# VALOR LIDO POR FALLBACK: CORROBORACAO
#
# O comprovante do cliente nem sempre traz o valor num rotulo explicito. O
# extrator cai em fallback:maior_valor_seguro, chega ao numero certo e grava
# CAMPO_BAIXA. A remessa ficava INCOMPLETA mesmo com o valor correto.
#
# Medicao no acervo: das 58 remessas com valor em BAIXA, 39 tem valor igual
# ao da guia ou ao pago pela Jadlog. As outras 19 nao batem e continuam
# reprovando - parte delas deve ser pagamento parcial de verdade.
#
# Regra: BAIXA nao reprova quando o valor corrobora uma referencia.
# NAO_LIDO continua reprovando. Sem referencia, continua reprovando.
#
# Mesmo criterio que pdf_reader ja aplica ao CNPJ da guia.
# ---------------------------------------------------------------------------

# chave do campo no dicionario devolvido por extrair_por_tipo
_CHAVE_EXTRAIDA = {"valor_reembolso": "valor_reembolso"}
# chave do mesmo campo na linha do banco
_CHAVE_BANCO = {"valor_reembolso": "valor_reembolso_cliente"}


def _numero(valor):
    """Converte para float sem estourar. None quando nao da."""
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _corrobora(valor, referencias) -> bool:
    """Diz se o valor bate com alguma referencia, dentro da tolerancia."""
    a = _numero(valor)
    if a is None:
        return False
    for referencia in referencias or ():
        b = _numero(referencia)
        if b is not None and abs(a - b) <= TOLERANCIA_VALOR:
            return True
    return False


def _referencias_valor(documentos: list) -> list:
    """Valores de comparacao: pago pela Jadlog e valor da guia."""
    referencias = []
    for tipo, campo in (
        (TipoDoc.COMP_JADLOG, "valor_pago_jadlog"),
        (TipoDoc.GUIA, "valor_guia"),
    ):
        for doc in documentos:
            if doc.get("tipo") != tipo:
                continue
            valor = _numero((doc.get("campos") or {}).get(campo))
            if valor is not None:
                referencias.append(valor)
                break
    return referencias


def _estado_satisfaz(campo: str, estado, campos: dict, referencias) -> bool:
    """Diz se o estado do campo ja satisfaz a exigencia do tipo."""
    if estado == CAMPO_OK:
        return True
    if estado != CAMPO_BAIXA:
        return False
    chave = _CHAVE_EXTRAIDA.get(campo)
    if not chave:
        return False
    return _corrobora((campos or {}).get(chave), referencias)


def _valor_corrobora_registro(registro: dict, campo: str) -> bool:
    """Mesma regra sobre uma linha do banco, para a lista de pendencias."""
    chave = _CHAVE_BANCO.get(campo)
    if not chave:
        return False
    return _corrobora(
        registro.get(chave),
        (registro.get("valor_pago_jadlog"), registro.get("valor_guia")),
    )



def _campos_faltando(documento: dict, referencias=None) -> list[str]:
    """Lista os campos obrigatórios que não estão OK.

    referencias: valores de comparação para aceitar campo lido por fallback.
    Sem elas, o comportamento é o antigo (BAIXA reprova).
    """
    tipo = documento["tipo"]
    obrigatorios = CAMPOS_OBRIGATORIOS.get(tipo, ())
    estados = documento.get("estados", {})
    campos = documento.get("campos") or {}
    faltando = []
    for campo in obrigatorios:
        if _estado_satisfaz(campo, estados.get(campo), campos, referencias):
            continue
        faltando.append(campo)
    return faltando


def _motivo_incompleta(documento: dict, referencias=None) -> str:
    """Monta o texto que a tela mostra explicando o que faltou."""
    faltando = _campos_faltando(documento, referencias)
    if not faltando:
        return ""
    estados = documento.get("estados", {})
    partes = []
    for campo in faltando:
        nome = NOMES_CAMPOS.get(campo, campo)
        estado = estados.get(campo, CAMPO_NAO_LIDO)
        if estado == CAMPO_BAIXA:
            partes.append(f"{nome}: lido com baixa confiança")
        else:
            partes.append(f"{nome}: não encontrado")
    return "; ".join(partes)


def conferir_remessa(documentos: list[dict]) -> dict:
    """Verifica se a remessa está completa.

    v5: além dos campos obrigatórios, exige a presença de uma guia
    fiscal. Sem guia não existe remessa a conciliar — e antes a remessa
    sem guia passava como "completa" porque não havia campo nenhum
    para reprovar.
    """
    faltando = []
    motivos = []
    formato_guia = None
    referencias_valor = _referencias_valor(documentos)

    # v5 — a guia é pré-requisito de tudo.
    tipos_presentes = {doc["tipo"] for doc in documentos}
    if TipoDoc.GUIA not in tipos_presentes:
        faltando.append(
            {
                "arquivo": None,
                "tipo": TipoDoc.GUIA,
                "campo": "guia",
                "nome_campo": "Guia fiscal",
                "estado": CAMPO_NAO_LIDO,
            }
        )
        motivos.append("Guia fiscal: não anexada ou não reconhecida")

    for doc in documentos:
        if doc["tipo"] == TipoDoc.GUIA:
            formato_guia = doc.get("formato")
        campos_faltando = _campos_faltando(doc, referencias_valor)
        if not campos_faltando:
            continue
        for campo in campos_faltando:
            estado = doc["estados"].get(campo, CAMPO_NAO_LIDO)
            faltando.append(
                {
                    "arquivo": doc["caminho"].name,
                    "tipo": doc["tipo"],
                    "campo": campo,
                    "nome_campo": NOMES_CAMPOS.get(campo, campo),
                    "estado": estado,
                }
            )
        motivos.append(
            f"{doc['caminho'].name}: {_motivo_incompleta(doc, referencias_valor)}"
        )

    return {
        "completa": not faltando,
        "faltando": faltando,
        "motivo": " | ".join(motivos),
        "formato_guia": formato_guia,
    }


# ---------------------------------------------------------------------------
# MONTAGEM DO REGISTRO
# ---------------------------------------------------------------------------
def _primeiro(documentos: list[dict], tipo: str) -> dict | None:
    """Devolve o primeiro documento de um tipo, ou None."""
    for doc in documentos:
        if doc["tipo"] == tipo:
            return doc
    return None


def _calcular_cnpj_divergente(cnpj_guia, cnpj_comprovante) -> int | None:
    """Compara os dois CNPJs e devolve 1, 0 ou None.

    O CNPJ é SOMENTE LEITURA. Este valor vai para o banco e aparece na
    planilha na coluna CNPJ Divergente, mas não gera pendência, não entra
    na aba de divergências e não muda o status da remessa.

    - 1    -> os dois foram lidos e são diferentes
    - 0    -> os dois foram lidos e são iguais
    - None -> não houve comparação (um dos dois não foi lido)

    O None é importante: muitas remessas ficam em AGUARDANDO esperando o
    comprovante do cliente. Sem o comprovante não existe comparação
    possível, e gravar 0 faria a planilha afirmar que os CNPJs conferem
    quando ninguém comparou nada.
    """
    if not cnpj_guia or not cnpj_comprovante:
        return None
    return 1 if str(cnpj_guia) != str(cnpj_comprovante) else 0


def _dias_entre_datas(inicio, fim):
    """Dias corridos entre duas datas. None se faltar alguma.

    Aceita dd/mm/aaaa (formato da extracao) e aaaa-mm-dd (formato ISO que
    chega do banco em alguns caminhos). Data invalida devolve None: e
    melhor a planilha mostrar vazio do que um numero inventado.
    """
    from datetime import date

    def _converter(v):
        if not v:
            return None
        s = str(v).strip()[:10]
        try:
            if "/" in s:
                d, m, a = s.split("/")
                return date(int(a), int(m), int(d))
            a, m, d = s.split("-")
            return date(int(a), int(m), int(d))
        except (ValueError, TypeError):
            return None

    a, b = _converter(inicio), _converter(fim)
    if a is None or b is None:
        return None
    return (b - a).days


CAMPOS_CONTROLE = {
    # Nunca entram na marca manual: sao estado, nao dado do documento.
    "id",
    "numero_remessa",
    "status",
    "score",
    "data_importacao",
    "data_atualizacao",
    "campos_estado",
    "campos_manuais",
    "motivo_incompleta",
    "cnpj_divergente",
    "caminho_guia",
    "caminho_comp_jadlog",
    "caminho_comp_cliente",
}

# Colunas editaveis na tela que nao estao em NOMES_CAMPOS.
CAMPOS_EXTRA = {"uf"}


def _ler_campos_manuais(remessa: str) -> dict:
    """Campos corrigidos a mao, como {coluna: valor}.

    Devolve {} quando a remessa nao existe, a coluna nao existe ou o JSON
    esta corrompido. Falhar aqui nao pode derrubar o pipeline.
    """
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT campos_manuais FROM reembolsos WHERE numero_remessa=?",
                (remessa,),
            )
            linha = cur.fetchone()
    except Exception:
        return {}
    if not linha:
        return {}

    try:
        bruto = linha["campos_manuais"]
    except (TypeError, KeyError, IndexError):
        try:
            bruto = linha[0]
        except (TypeError, IndexError):
            return {}

    if not bruto:
        return {}
    try:
        dados = json.loads(bruto)
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(dados, dict):
        return {}
    return {k: v for k, v in dados.items() if k not in CAMPOS_CONTROLE}


def limpar_campos_manuais(remessa: str, campos=None) -> dict:
    """Remove a marca manual, total ou por campo.

    Use depois de corrigir a regra de leitura do PDF: enquanto a marca
    existir, o valor digitado continua vencendo o OCR.
    """
    atuais = _ler_campos_manuais(remessa)
    if not atuais:
        return {"ok": True, "removidos": []}

    if campos is None:
        restantes = {}
        removidos = sorted(atuais)
    else:
        alvo = set(campos)
        restantes = {k: v for k, v in atuais.items() if k not in alvo}
        removidos = sorted(k for k in atuais if k in alvo)

    with db.cursor() as cur:
        cur.execute(
            "UPDATE reembolsos SET campos_manuais=?, data_atualizacao=? "
            "WHERE numero_remessa=?",
            (
                json.dumps(restantes, ensure_ascii=False) if restantes else None,
                datetime.now().isoformat(timespec="seconds"),
                remessa,
            ),
        )
    log.info("Campos manuais de %s limpos: %s", remessa, ", ".join(removidos) or "nenhum")
    return {"ok": True, "removidos": removidos}


def _numero_local(v):
    """Valor numerico, ou None. Tolerante a texto e a virgula."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _so_digitos(v):
    if v is None or v == "":
        return ""
    return "".join(c for c in str(v) if c.isdigit())


def _variantes_titulo(s):
    """Formas plausiveis do mesmo numero de titulo.

    O titulo aparece como 00026380982 na guia e como 026380982-3 ou
    00026380982 no boleto. Sem essas variantes a comparacao falha por
    zero a esquerda ou por digito verificador.
    """
    out = {s}
    if len(s) > 1:
        out.add(s[:-1])
    if len(s) > 2:
        out.add(s[:-2])
    sem_zero = s.lstrip("0")
    if sem_zero:
        out.add(sem_zero)
        if len(sem_zero) > 1:
            out.add(sem_zero[:-1])
    return set(x for x in out if len(x) >= 7)


def _mesmo_titulo(a, b):
    """Diz se dois numeros apontam para o mesmo titulo."""
    da = _so_digitos(a)
    dd = _so_digitos(b)
    if not da or not dd:
        return False
    if da == dd:
        return True
    if _variantes_titulo(da) & _variantes_titulo(dd):
        return True
    menor, maior = (da, dd) if len(da) <= len(dd) else (dd, da)
    return len(menor) >= 7 and menor in maior


def _remessas_com_numero_guia(numero, exceto=None):
    """Remessas do banco, exceto esta, que ja usam este numero de guia.

    Evidencia externa a pasta: se o numero de uma guia ja e de outra
    remessa, essa guia nao pertence a esta.
    """
    if not numero:
        return []
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT numero_remessa FROM reembolsos "
                "WHERE numero_guia = ? AND numero_remessa <> ?",
                (str(numero), str(exceto or "")),
            )
            return [str(r["numero_remessa"]) for r in cur.fetchall()]
    except Exception as e:
        log.warning("Falha ao consultar numero_guia %s: %s", numero, e)
        return []


def _escolher_guia(documentos, remessa=None):
    """Escolhe a guia desta remessa sem depender de ordem alfabetica.

    A pasta pode conter guias de remessas diferentes. NAO usar o valor
    do comprovante Jadlog como evidencia: numa pasta contaminada a guia
    errada e o comprovante errado formam o par de outra remessa e
    concordam entre si.
    """
    guias = [d for d in documentos if d.get("tipo") == TipoDoc.GUIA]
    if not guias:
        return None
    if len(guias) == 1:
        return guias[0]

    atual = {}
    if remessa:
        try:
            atual = db.buscar_por_remessa(remessa) or {}
        except Exception as e:
            log.warning("Falha ao buscar %s para escolher a guia: %s", remessa, e)
            atual = {}

    numero_banco = str(atual.get("numero_guia") or "").strip()
    valor_banco = _numero_local(atual.get("valor_guia"))

    escolhida = None
    motivo = ""

    if numero_banco:
        casam = [
            g for g in guias
            if str((g.get("campos", {}) or {}).get("numero_guia") or "").strip()
            == numero_banco
        ]
        if casam:
            escolhida = casam[0]
            motivo = "numero_guia ja gravado no banco"

    if escolhida is None and valor_banco is not None:
        casam = []
        for g in guias:
            v = _numero_local((g.get("campos", {}) or {}).get("valor_guia"))
            if v is not None and abs(v - valor_banco) <= TOLERANCIA_VALOR:
                casam.append(g)
        if len(casam) == 1:
            escolhida = casam[0]
            motivo = "valor_guia ja gravado no banco"

    if escolhida is None:
        livres = []
        for g in guias:
            numero = (g.get("campos", {}) or {}).get("numero_guia")
            donas = _remessas_com_numero_guia(numero, remessa)
            if donas:
                log.info(
                    "Guia %s ignorada: numero %s ja e da remessa %s",
                    Path(g["caminho"]).name,
                    numero,
                    donas[0],
                )
                continue
            livres.append(g)
        if len(livres) == 1:
            escolhida = livres[0]
            motivo = "unica guia sem dono em outra remessa"
        elif len(livres) > 1:
            escolhida = livres[0]
            motivo = "sem ancora; primeira entre %d guias sem dono" % len(livres)
        else:
            escolhida = guias[0]
            motivo = "todas as guias ja pertencem a outras remessas"

    log.warning(
        "Remessa %s com %d guias na pasta. Escolhida %s (%s). "
        "Confira: a pasta pode ter remessas misturadas.",
        remessa or "?",
        len(guias),
        Path(escolhida["caminho"]).name,
        motivo,
    )
    return escolhida


def _escolher_comp_cliente(documentos, guia, remessa=None):
    """Escolhe o comprovante do cliente sem depender de ordem alfabetica.

    Mesma fragilidade da guia. Ancora no valor ja gravado no banco e,
    na falta dele, no valor da guia escolhida.
    """
    candidatos = [
        d for d in documentos if d.get("tipo") == TipoDoc.COMP_CLIENTE
    ]
    if not candidatos:
        return None
    if len(candidatos) == 1:
        return candidatos[0]

    alvo = None
    if remessa:
        try:
            atual = db.buscar_por_remessa(remessa) or {}
            alvo = _numero_local(atual.get("valor_reembolso_cliente"))
        except Exception:
            alvo = None
    if alvo is None:
        alvo = _numero_local(((guia or {}).get("campos", {}) or {}).get("valor_guia"))

    if alvo is not None:
        casam = []
        for d in candidatos:
            v = _numero_local(
                (d.get("campos", {}) or {}).get("valor_reembolso")
            )
            if v is not None and abs(v - alvo) <= TOLERANCIA_VALOR:
                casam.append(d)
        if len(casam) == 1:
            log.info(
                "Comprovante do cliente escolhido pelo valor %.2f: %s",
                alvo,
                Path(casam[0]["caminho"]).name,
            )
            return casam[0]

    log.warning(
        "Remessa %s com %d comprovantes do cliente. Mantendo o primeiro: "
        "%s. Confira o vinculo.",
        remessa or "?",
        len(candidatos),
        Path(candidatos[0]["caminho"]).name,
    )
    return candidatos[0]


def _escolher_comprovante_jadlog(documentos, guia):
    """Escolhe o comprovante Jadlog que pertence a esta guia.

    A pasta de uma remessa pode ter mais de um comprovante Jadlog.
    Antes a escolha era o primeiro em ordem alfabetica, o que ligava a
    remessa ao comprovante de outra pessoa.

    A ordem de escolha e:
      1. numero do titulo (numero_guia da guia x nosso_numero do boleto)
      2. valor (valor_guia x valor_pago_jadlog)
      3. o primeiro da lista, como antes, com aviso no log
    """
    candidatos = [
        d for d in documentos if d.get("tipo") == TipoDoc.COMP_JADLOG
    ]
    if not candidatos:
        return None
    if len(candidatos) == 1:
        return candidatos[0]

    campos_guia = (guia or {}).get("campos", {}) or {}
    numero_titulo = campos_guia.get("numero_guia")

    if numero_titulo:
        por_titulo = [
            d for d in candidatos
            if _mesmo_titulo(
                numero_titulo,
                (d.get("campos", {}) or {}).get("nosso_numero"),
            )
        ]
        if por_titulo:
            if len(por_titulo) > 1:
                log.warning(
                    "Remessa com %d comprovantes do mesmo numero de "
                    "titulo; mantendo o primeiro",
                    len(por_titulo),
                )
            log.info(
                "Comprovante Jadlog escolhido pelo numero do titulo: %s",
                Path(por_titulo[0]["caminho"]).name,
            )
            return por_titulo[0]

    valor_guia = _numero_local(campos_guia.get("valor_guia"))
    if valor_guia is not None:
        por_valor = []
        for d in candidatos:
            v = _numero_local(
                (d.get("campos", {}) or {}).get("valor_pago_jadlog")
            )
            if v is not None and abs(v - valor_guia) <= TOLERANCIA_VALOR:
                por_valor.append(d)
        if por_valor:
            log.info(
                "Comprovante Jadlog escolhido pelo valor %.2f: %s",
                valor_guia,
                Path(por_valor[0]["caminho"]).name,
            )
            return por_valor[0]

    log.warning(
        "Remessa com %d comprovantes Jadlog e nenhum casa com a guia "
        "(titulo %s, valor %s). Mantendo o primeiro: %s",
        len(candidatos),
        numero_titulo or "-",
        ("%.2f" % valor_guia) if valor_guia is not None else "-",
        Path(candidatos[0]["caminho"]).name,
    )
    return candidatos[0]


def _avisar_guias_conflitantes(remessa, documentos):
    """Avisa no log quando a pasta tem guias de valores diferentes.

    Uma pasta de remessa deve conter UM conjunto documental. Quando
    aparecem duas guias com valores diferentes, uma delas pertence a
    outra remessa - sintoma de importacao misturada, nao de leitura.
    """
    guias = [d for d in documentos if d.get("tipo") == TipoDoc.GUIA]
    if len(guias) < 2:
        return
    valores = set()
    for g in guias:
        v = _numero_local((g.get("campos", {}) or {}).get("valor_guia"))
        if v is not None:
            valores.add(round(v, 2))
    if len(valores) > 1:
        log.warning(
            "Remessa %s: %d guias com valores diferentes na mesma pasta "
            "(%s). Provavel mistura de remessas na importacao.",
            remessa,
            len(guias),
            ", ".join("%.2f" % v for v in sorted(valores)),
        )


# ---------------------------------------------------------------- v8 instituicao
# Instituicao do comprovante de REEMBOLSO DO CLIENTE.
#
# Regra calibrada contra 234 comprovantes reais. Em layouts com os blocos
# "dados do pagador" e "dados do recebedor", o campo "instituicao"
# pertence ao RECEBEDOR - e o recebedor e a Jadlog, que recebe no Banco do
# Brasil. Usar esse campo rotulava 30 clientes de outros bancos como BB.
# Por isso a busca fica restrita ao bloco do pagador.
import re as _re_inst

_INS_MARCA_PAG = ("dados do pagador", "dados de quem esta pagando",
                  "dados de quem está pagando", "quem pagou", "pagador pagador")
_INS_MARCA_REC = ("dados do recebedor", "dados de quem esta recebendo",
                  "dados de quem está recebendo", "dados de quem recebe",
                  "quem recebeu", "recebedor recebedor")
_INS_MARCA_ORG = ("origem e destino",)
_INS_TETO = 520
_INS_JANELA = 40
_INS_FOLGA = 20

# Assinatura do EMISSOR do comprovante = banco do cliente.
_INS_ITAU = (r"4090\s*1685", r"www\.itau\.com\.br", r"0800\s*570\s*0011")

_INS_BANCOS = (
    ("ITAU", (r"4090\s*1685", r"www\.itau\.com\.br", r"ita[uú]\s*unibanco",
              r"\bbco\s+ita[uú]", r"banco\s+ita[uú]")),
    ("BANCO_DO_BRASIL", (r"entre\s+contas\s+correntes\s+bb", r"bb\s*tecnologia",
                         r"banco\s+do\s+brasil", r"\bbco\s+do\s+brasil")),
    ("CAIXA", (r"caixa\s+econ[oô]mica",)),
    ("BRADESCO", (r"bradesco",)),
    ("SANTANDER", (r"santander",)),
    ("NUBANK", (r"nubank", r"nu\s+pagamentos")),
    ("INTER", (r"banco\s+inter", r"\bbco\s+inter",
               r"3003\s*4070", r"0800\s*940\s*7772")),
    ("C6", (r"\bc6\s*bank\b",)),
    ("PICPAY", (r"picpay",)),
    ("MERCADO_PAGO", (r"mercado\s+pago",)),
    ("SICOOB", (r"sicoob",)),
    ("SICREDI", (r"sicredi",)),
    ("VIACREDI", (r"viacredi",)),
    ("CRESOL", (r"cresol",)),
    ("UNICRED", (r"unicred",)),
    ("BANRISUL", (r"banrisul",)),
    ("SAFRA", (r"\bsafra\b",)),
)

_INS_LAYOUT = (("pix", r"\bpix\b"),
               ("entre_contas", r"entre\s+contas"),
               ("ted", r"\bted\b"),
               ("doc", r"\bdoc\b"),
               ("transferencia", r"transfer[eê]ncia"))

_INS_FATURA = _re_inst.compile(
    r"invoice\s+jadlog|n[ºo°]\s*da\s*fatura"
    r"|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp"
)


def _ins_ancoras(t):
    """Posicoes logo APOS cada marcador, com sobrepostos agrupados.

    O layout da Caixa repete o marcador ("pagador pagador pagador"). Sem
    agrupar, a segunda ocorrencia virava fim do bloco e o bloco nascia
    vazio - foi o que fez CAIXA zerar em versoes anteriores.
    """
    raw = []
    for marca, tipo in ([(m, "pag") for m in _INS_MARCA_PAG]
                        + [(m, "rec") for m in _INS_MARCA_REC]
                        + [(m, "org") for m in _INS_MARCA_ORG]):
        i = 0
        while True:
            p = t.find(marca, i)
            if p < 0:
                break
            raw.append((p, tipo, len(marca)))
            i = p + 1
    if not raw:
        return []
    raw.sort(key=lambda x: x[0])
    out, i = [], 0
    while i < len(raw):
        j = i
        while (j + 1 < len(raw) and raw[j + 1][1] == raw[j][1]
               and raw[j + 1][0] - raw[j][0] <= _INS_JANELA):
            j += 1
        out.append((raw[j][0] + raw[j][2], raw[j][1]))
        i = j + 1
    return sorted(out)


def _ins_bloco(t, tipo):
    """Trecho do bloco pedido, ate a proxima ancora."""
    anc = _ins_ancoras(t)
    alvo = [p for p, k in anc if k == tipo]
    if not alvo:
        return ""
    p = alvo[0]
    fim = next((q for q, _ in anc if q > p + _INS_FOLGA), len(t))
    return t[p:min(fim, p + _INS_TETO)]


def _ins_bancos(texto):
    """Bancos presentes, com a posicao do primeiro match de cada um."""
    achados = []
    for nome, pats in _INS_BANCOS:
        for pat in pats:
            m = _re_inst.search(pat, texto)
            if m:
                achados.append((nome, m.start()))
                break
    return sorted(achados, key=lambda x: x[1])


def _ins_por_rotulo(texto):
    """Banco declarado logo depois da palavra 'instituicao'.

    E o campo do banco do pagador quando o documento o nomeia.
    """
    m = _re_inst.search(r"institui[cç][aã]o", texto)
    if not m:
        return None
    achados = _ins_bancos(texto[m.end():])
    if not achados or achados[0][1] > 80:
        return None
    return achados[0][0]


def _ins_detectar(t):
    """Instituicao do BANCO DO CLIENTE, ou None."""
    # 1. emissor do comprovante: assinatura exclusiva do Itau
    for pat in _INS_ITAU:
        if _re_inst.search(pat, t):
            return "ITAU"

    pag = _ins_bloco(t, "pag")
    if pag:
        nome = _ins_por_rotulo(pag)
        if nome:
            return nome
        achados = _ins_bancos(pag)
        if achados:
            return achados[0][0]

    org = _ins_bloco(t, "org")
    if org:
        nome = _ins_por_rotulo(org)
        if nome:
            return nome
        achados = _ins_bancos(org)
        if achados:
            return achados[0][0]

    if _re_inst.search(r"entre\s+contas\s+correntes\s+bb", t):
        return "BANCO_DO_BRASIL"

    rodape = _ins_bancos(t[-420:])
    if len(rodape) == 1:
        return rodape[0][0]

    rec = _ins_bloco(t, "rec")
    resto = t.replace(rec, " ") if rec else t
    if pag:
        resto = resto.replace(pag, " ")
    achados = _ins_bancos(resto)
    if achados:
        return achados[0][0]

    cabecalho = _ins_bancos(t[:220])
    if len(cabecalho) == 1:
        return cabecalho[0][0]

    if _re_inst.search(r"via\s+sispag", t):
        return "BANCO_DO_BRASIL"
    return None


def _instituicao_e_layout(texto):
    """(instituicao, layout) do comprovante do cliente.

    Leitura apenas. Nao decide status, nao gera pendencia, nao bloqueia
    remessa. Serve para a planilha mostrar de qual banco o cliente pagou.
    """
    t = _re_inst.sub(r"\s+", " ", (texto or "")).strip().lower()

    if len(t) < 40:
        # Sem texto: comprovante escaneado. Nao e falha de leitura, e PDF
        # sem camada de texto.
        return "NAO INFORMADO - ESCANEADO", "indefinido"

    if _INS_FATURA.search(t):
        # Fatura emitida pela Jadlog nao e comprovante de pagamento.
        return "FATURA DA JADLOG", "fatura"

    instituicao = _ins_detectar(t) or "NAO INFORMADO"

    layout = "indefinido"
    for nome, pat in _INS_LAYOUT:
        if _re_inst.search(pat, t):
            layout = nome
            break
    return instituicao, layout


def _montar_registro(remessa: str, documentos: list[dict], conferencia: dict) -> dict:
    """Monta o dicionário que vai para o banco."""
    # v6 - a guia e o comprovante do cliente sao escolhidos por
    # ancora do banco e por exclusao de numero que ja pertence a
    # outra remessa, nunca por ordem alfabetica de arquivo.
    guia = _escolher_guia(documentos, remessa)
    # v5 - o comprovante Jadlog e escolhido pelo numero do titulo e
    # pelo valor, nao pela ordem alfabetica do arquivo.
    comp_jadlog = _escolher_comprovante_jadlog(documentos, guia)
    comp_cliente = _escolher_comp_cliente(documentos, guia, remessa)
    # v5 - registra no log quando a pasta tem guias de valores
    # diferentes (remessas misturadas na importacao).
    _avisar_guias_conflitantes(remessa, documentos)

    # Motivo explícito: None quando completa, texto quando incompleta.
    # Sem isso, o motivo de uma leitura anterior ficaria gravado para
    # sempre e a planilha mostraria falha em remessa já resolvida.
    if conferencia["completa"]:
        motivo = None
        status = Status.AGUARDANDO
    else:
        motivo = conferencia["motivo"] or "Campos obrigatórios não lidos"
        status = Status.INCOMPLETA

    registro = {
        "numero_remessa": remessa,
        "status": status,
        "score": 0,
        "motivo_incompleta": motivo,
        "formato_guia": conferencia["formato_guia"],
        "campos_estado": json.dumps(
            {doc["caminho"].name: doc.get("estados", {}) for doc in documentos},
            ensure_ascii=False,
        ),
    }

    if guia:
        c = guia["campos"]
        registro["caminho_guia"] = str(guia["caminho"])
        registro["valor_guia"] = c.get("valor_guia")
        registro["data_vencimento"] = c.get("data_vencimento")
        registro["data_emissao"] = c.get("data_emissao")
        registro["numero_guia"] = c.get("numero_guia")
        registro["numero_nf"] = c.get("numero_nf")
        registro["tributo"] = c.get("tributo")
        registro["uf"] = c.get("uf")
        registro["cliente"] = c.get("cliente")
        registro["tomador"] = c.get("cliente")
        registro["cnpj_guia"] = c.get("cnpj")
        if c.get("cnpj"):
            registro["cnpj_cliente"] = c["cnpj"]

    if comp_jadlog:
        c = comp_jadlog["campos"]
        registro["caminho_comp_jadlog"] = str(comp_jadlog["caminho"])
        registro["valor_pago_jadlog"] = c.get("valor_pago_jadlog")
        registro["data_pagamento_jadlog"] = c.get("data_pagamento_jadlog")

    if comp_cliente:
        c = comp_cliente["campos"]
        registro["caminho_comp_cliente"] = str(comp_cliente["caminho"])
        registro["valor_reembolso_cliente"] = c.get("valor_reembolso")
        registro["data_reembolso_cliente"] = c.get("data_reembolso")
        registro["cnpj_comprovante"] = c.get("cnpj_pagador")
        # v8 - instituicao e layout do comprovante do CLIENTE.
        # Leitura apenas: nao decide status, nao gera pendencia.
        registro["instituicao_comprovante"], registro["layout_comprovante"] = (
            _instituicao_e_layout(c.get("texto") or "")
        )
        # v8 - instituicao e layout do comprovante do CLIENTE.
        # Leitura apenas: nao decide status, nao gera pendencia.
        registro["instituicao_comprovante"], registro["layout_comprovante"] = (
            _instituicao_e_layout(c.get("texto") or "")
        )

    # Comparação de CNPJ feita aqui, não só no persistence.
    # O resultado é informativo: vai para a planilha, não decide nada.
    # Correcao feita a mao vence a leitura do PDF. Sem isso, um
    # reprocessar sobrescrevia o valor digitado na tela com o texto do
    # OCR — que era exatamente o que estava errado.
    manuais = _ler_campos_manuais(remessa)
    if manuais:
        registro.update(manuais)
        if "cnpj_guia" in manuais and "cnpj_cliente" not in manuais:
            registro["cnpj_cliente"] = manuais["cnpj_guia"]

    # Comparação de CNPJ feita aqui, não só no persistence.
    # O resultado é informativo: vai para a planilha, não decide nada.
    registro["cnpj_divergente"] = _calcular_cnpj_divergente(
        registro.get("cnpj_guia"),
        registro.get("cnpj_comprovante"),
    )
    # dias_reembolso: dias corridos entre o pagamento da Jadlog e o
    # reembolso do cliente. O export calculava isso na hora e o banco
    # ficava NULL, entao o dashboard (que le do banco) nunca encontrava
    # registro com dias preenchidos e o tempo medio nunca era impresso.
    registro["dias_reembolso"] = _dias_entre_datas(
        registro.get("data_pagamento_jadlog"),
        registro.get("data_reembolso_cliente"),
    )

    return registro


# ---------------------------------------------------------------------------
# PROCESSAMENTO DE UMA REMESSA
# ---------------------------------------------------------------------------
def processar_remessa(pasta: Path, remessa: str | None = None) -> dict:
    """Processa uma pasta de remessa do começo ao fim."""
    pasta = Path(pasta)
    if remessa is None:
        remessa = pasta.name

    log.info("Processando remessa %s em %s", remessa, pasta)

    # 1) Listar e classificar
    arquivos = _listar_documentos(pasta)
    if not arquivos:
        log.warning("Remessa %s sem documentos", remessa)
        return {
            "ok": False,
            "remessa": remessa,
            "motivo": "Pasta sem documentos",
            "documentos": [],
            "conferencia": {
                "completa": False,
                "faltando": [],
                "motivo": "Pasta vazia",
            },
        }

    grupos = _separar_por_tipo(arquivos)

    # 2) Extrair
    documentos = []
    for tipo, itens in grupos.items():
        for item in itens:
            doc = _extrair_documento(item)
            documentos.append(doc)

    # 3) Resgates que dependem do texto bruto, depois da extracao
    _resgatar_campos(documentos)

    # 4) Conferir
    conferencia = conferir_remessa(documentos)

    # 4) Gravar
    registro = _montar_registro(remessa, documentos, conferencia)

    # Traduz os campos de identificacao da extracao para as colunas da
    # tabela. O upsert descarta chave sem coluna homonima - e por isso
    # autenticacao, nosso_numero e id_transacao nunca chegavam ao banco.
    _mapear_identificacao(registro, documentos)
    try:
        db.upsert_reembolso(registro)
    except Exception as e:
        log.error("Falha ao gravar remessa %s: %s", remessa, e)
        return {
            "ok": False,
            "remessa": remessa,
            "motivo": f"Erro ao gravar: {e}",
            "documentos": documentos,
            "conferencia": conferencia,
        }

    # 5) Aprender layout - desligado por APRENDER_LAYOUT
    if APRENDER_LAYOUT:
        for doc in documentos:
            _aprender_layout(doc)

    # 6) Conciliação só roda em remessa completa
    resultado_conciliacao = None
    if conferencia["completa"]:
        try:
            from conciliation_engine import conciliar

            resultado_conciliacao = conciliar(remessa)
            if resultado_conciliacao:
                from persistence import salvar_resultado

                salvar_resultado(resultado_conciliacao)
        except ImportError:
            log.debug("conciliation_engine não disponível — remessa só gravada")
        except Exception as e:
            log.error("Falha na conciliação de %s: %s", remessa, e)

    status_final = registro["status"]
    if resultado_conciliacao:
        status_final = resultado_conciliacao.get("status_final", status_final)

    log.info(
        "Remessa %s: %s | %d documento(s) | %s",
        remessa,
        status_final,
        len(documentos),
        "completa"
        if conferencia["completa"]
        else f"INCOMPLETA ({conferencia['motivo']})",
    )

    return {
        "ok": True,
        "remessa": remessa,
        "status": status_final,
        "completa": conferencia["completa"],
        "motivo": conferencia["motivo"],
        "formato_guia": conferencia["formato_guia"],
        "documentos": [
            {
                "arquivo": d["caminho"].name,
                "tipo": d["tipo"],
                "confianca": d["confianca"],
                "formato": d.get("formato"),
                "completo": d["completo"],
                "estados": d["estados"],
                "campos": {
                    k: v
                    for k, v in d["campos"].items()
                    if k not in ("texto", "_rotulos", "estados")
                },
                "texto": d["campos"].get("texto", ""),
            }
            for d in documentos
        ],
        "conferencia": conferencia,
        "conciliacao": resultado_conciliacao,
    }


# ---------------------------------------------------------------------------
# PROCESSAMENTO EM LOTE
# ---------------------------------------------------------------------------
def _pastas_ignoradas(nome: str) -> bool:
    """Diz se o nome de pasta é lixo conhecido do projeto."""
    return nome.startswith((".", "__")) or nome in IGNORAR_PASTAS


def _tem_documentos(pasta: Path) -> bool:
    """Diz se a pasta tem ao menos um arquivo que o sistema lê.

    v5 — filtro por conteúdo real. Uma pasta só entra na fila se tiver
    PDF, imagem ou planilha dentro. É o que impede .git, .venv e logs de
    entrarem como remessa.
    """
    extensoes = EXT_TEXTO | EXT_PLANILHA
    try:
        return any(
            f.is_file() and f.suffix.lower() in extensoes for f in pasta.iterdir()
        )
    except OSError:
        return False


def _resolver_pastas(raiz: Path | None, remessas) -> list[Path]:
    """Resolve a lista de pastas a processar.

    Aceita três situações:
    1. remessas preenchido com caminhos completos -> usa como estão
    2. remessas preenchido com nomes de subpasta -> junta com a raiz
    3. remessas vazio -> lista as subpastas válidas da raiz

    v5 — filtro duplo:
    - por nome, nas duas situações (IGNORAR_PASTAS e nomes ocultos);
    - por conteúdo, apenas na listagem automática. Quando o usuário
      escolhe a pasta de propósito, ela é processada mesmo vazia, para
      que o erro apareça na tela em vez de ser silenciado.
    """
    if remessas:
        pastas = []
        for item in remessas:
            p = Path(item)
            if not p.is_absolute() and raiz is not None:
                candidato = Path(raiz) / item
                if candidato.is_dir():
                    p = candidato
            if _pastas_ignoradas(p.name):
                log.warning("Pasta ignorada por nome: %s", p)
                continue
            if p.is_dir():
                pastas.append(p)
            else:
                log.warning("Pasta de remessa não encontrada: %s", item)
        return pastas

    if raiz is None:
        return []

    raiz = Path(raiz)
    if not raiz.is_dir():
        return []

    pastas = []
    for p in sorted(raiz.iterdir()):
        if not p.is_dir():
            continue
        if _pastas_ignoradas(p.name):
            continue
        if not _tem_documentos(p):
            log.info("Pasta sem documentos, ignorada no lote: %s", p.name)
            continue
        pastas.append(p)
    return pastas


def _ja_existe(remessa: str) -> bool:
    """Diz se a remessa já está no banco."""
    try:
        return db.buscar_por_remessa(remessa) is not None
    except Exception as e:
        log.warning("Falha ao consultar remessa %s: %s", remessa, e)
        return False


def processar_pasta_raiz(
    raiz: Path | None = None,
    remessas: list | None = None,
    apenas_novas: bool = False,
) -> dict:
    """Processa remessas em lote.

    Aceita três formas de chamada, para não quebrar nenhum chamador:
        processar_pasta_raiz(raiz)                      # main.py
        processar_pasta_raiz(raiz)                      # menu_console.py
        processar_pasta_raiz(raiz, remessas=[...],      # app.py
                             apenas_novas=True)

    raiz          pasta que contém as subpastas de remessa
    remessas      lista de pastas específicas (caminho ou nome). Quando
                  vazia, processa as subpastas válidas da raiz.
    apenas_novas  quando True, pula remessas que já existem no banco

    Devolve um resumo com total, completas, incompletas, puladas e erros.
    """
    if raiz is None and not remessas:
        return {"ok": False, "motivo": "Nenhuma pasta informada"}

    subpastas = _resolver_pastas(raiz, remessas)
    if not subpastas:
        origem = raiz if raiz is not None else "lista de remessas"
        return {"ok": False, "motivo": f"Nenhuma pasta para processar em: {origem}"}

    resultados = []
    completas = 0
    incompletas = 0
    puladas = 0
    erros = 0

    for i, pasta in enumerate(subpastas, start=1):
        nome = pasta.name
        if apenas_novas and _ja_existe(nome):
            log.info("[%d/%d] %s — já existe, pulada", i, len(subpastas), nome)
            puladas += 1
            continue

        log.info("[%d/%d] %s", i, len(subpastas), nome)
        try:
            r = processar_remessa(pasta)
        except Exception as e:
            log.error("Erro em %s: %s", nome, e)
            resultados.append({"ok": False, "remessa": nome, "motivo": str(e)})
            erros += 1
            continue

        resultados.append(r)
        if not r.get("ok"):
            erros += 1
        elif r.get("completa"):
            completas += 1
        else:
            incompletas += 1

    resumo = {
        "ok": True,
        "total": len(subpastas),
        "completas": completas,
        "incompletas": incompletas,
        "puladas": puladas,
        "erros": erros,
        "resultados": resultados,
    }
    log.info(
        "Lote concluído: %d remessas | %d completas | %d incompletas | "
        "%d puladas | %d erros",
        len(subpastas),
        completas,
        incompletas,
        puladas,
        erros,
    )
    return resumo


# ---------------------------------------------------------------------------
# CORREÇÃO MANUAL
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# IDENTIFICACAO DO DOCUMENTO -> COLUNA
#
# _montar_registro copia campo por campo e nao inclui autenticacao,
# nosso_numero nem id_transacao. O upsert descarta chave sem coluna
# homonima, entao os tres nunca chegavam ao banco.
#
# A traducao e POR TIPO de documento: "autenticacao" existe no comprovante
# Jadlog e no do cliente, e cada um vai para uma coluna diferente.
#
# Os campos vivem em doc["campos"], nao no nivel de doc.
# ---------------------------------------------------------------------------

MAPA_IDENTIFICACAO = {
    TipoDoc.COMP_JADLOG: {
        "autenticacao": "autenticacao_jadlog",
        "nosso_numero": "nosso_numero_jadlog",
    },
    TipoDoc.COMP_CLIENTE: {
        # O PIX nao tem autenticacao; quando o layout bancario trouxer, vale.
        "autenticacao": "autenticacao_cliente",
        "id_transacao": "id_transacao_cliente",
    },
}


def _mapear_identificacao(registro: dict, documentos: list[dict]) -> dict:
    """Copia os campos de identificacao para as colunas correspondentes.

    Nao sobrescreve valor ja presente no registro e ignora campo vazio.
    """
    for doc in documentos or []:
        mapa = MAPA_IDENTIFICACAO.get(doc.get("tipo"))
        if not mapa:
            continue
        campos = doc.get("campos") or {}
        for campo, coluna in mapa.items():
            valor = campos.get(campo)
            if not valor:
                continue
            if registro.get(coluna):
                continue
            registro[coluna] = valor
            log.debug(
                "Identificacao %s: %s = %.40s",
                doc.get("tipo"), coluna, str(valor),
            )
    return registro


MAPA_NOMES_COLUNA = {
    # A tela usa o nome do campo na extracao; a tabela usa outro nome.
    "cnpj": "cnpj_guia",
    "valor_reembolso": "valor_reembolso_cliente",
    "data_reembolso": "data_reembolso_cliente",
}

_COLUNAS_TABELA = None


def _colunas_reembolsos() -> set:
    """Nomes das colunas reais da tabela reembolsos, lidos uma vez."""
    global _COLUNAS_TABELA
    if _COLUNAS_TABELA is None:
        with db.cursor() as cur:
            cur.execute("PRAGMA table_info(reembolsos)")
            _COLUNAS_TABELA = {r[1] for r in cur.fetchall()}
    return _COLUNAS_TABELA


def aplicar_correcoes(remessa: str, correcoes: dict) -> dict:
    """Aplica as correções feitas na tela de conferência.

    A tela trabalha com os nomes da extração (cnpj, valor_reembolso,
    data_reembolso); a tabela usa nomes diferentes para esses três. Antes
    o nome ia direto para o UPDATE e o SQLite falhava com "no such
    column", derrubando a gravação inteira — inclusive os campos que
    estavam corretos na mesma correção.
    """
    atual = db.buscar_por_remessa(remessa)
    if not atual:
        return {"ok": False, "motivo": "Remessa não encontrada"}

    campos_validos = set(NOMES_CAMPOS.keys()) | CAMPOS_EXTRA
    colunas = _colunas_reembolsos()
    aplicadas = {}   # nome de coluna -> valor (vai para o UPDATE)
    corrigidos = {}  # nome da extração -> valor (estados e reavaliação)
    for campo, valor in correcoes.items():
        if campo not in campos_validos:
            log.warning("Campo desconhecido ignorado: %s", campo)
            continue
        coluna = MAPA_NOMES_COLUNA.get(campo, campo)
        if coluna not in colunas:
            log.warning("Campo %s nao tem coluna na tabela (%s) — ignorado", campo, coluna)
            continue
        aplicadas[coluna] = valor
        corrigidos[campo] = valor

    if not corrigidos:
        return {"ok": False, "motivo": "Nenhum campo válido para corrigir"}

    # Atualiza os estados: campo corrigido à mão passa a OK
    estados = {}
    if atual.get("campos_estado"):
        try:
            estados = json.loads(atual["campos_estado"])
        except json.JSONDecodeError:
            estados = {}

    for campo in corrigidos:
        for arquivo, mapa in estados.items():
            if isinstance(mapa, dict) and campo in mapa:
                mapa[campo] = CAMPO_OK

    aplicadas["campos_estado"] = json.dumps(estados, ensure_ascii=False)

    # Marca os campos corrigidos a mao. O reprocessamento respeita esta
    # lista: o valor digitado prevalece sobre a nova leitura do PDF.
    _manuais = _ler_campos_manuais(remessa)
    _manuais.update({k: v for k, v in aplicadas.items() if k not in CAMPOS_CONTROLE})
    aplicadas["campos_manuais"] = json.dumps(_manuais, ensure_ascii=False, default=str)

    # Reavalia a completude com os valores corrigidos
    faltando = _reavaliar_faltando(atual, corrigidos)
    if not faltando:
        aplicadas["status"] = Status.AGUARDANDO
        aplicadas["motivo_incompleta"] = None
    else:
        aplicadas["status"] = Status.INCOMPLETA
        aplicadas["motivo_incompleta"] = "; ".join(faltando)

    # Recalcula a divergência de CNPJ com os valores corrigidos.
    # Informativo: só atualiza a coluna da planilha.
    valores_finais = {**atual, **aplicadas}
    aplicadas["cnpj_divergente"] = _calcular_cnpj_divergente(
        valores_finais.get("cnpj_guia"),
        valores_finais.get("cnpj_comprovante"),
    )

    with db.cursor() as cur:
        sets = ",".join(f"{k}=?" for k in aplicadas)
        cur.execute(
            f"UPDATE reembolsos SET {sets}, data_atualizacao=? WHERE numero_remessa=?",
            list(aplicadas.values())
            + [datetime.now().isoformat(timespec="seconds"), remessa],
        )

    log.info(
        "Correções aplicadas em %s: %s | status %s",
        remessa,
        ", ".join(corrigidos.keys()),
        aplicadas["status"],
    )

    return {
        "ok": True,
        "remessa": remessa,
        "campos_corrigidos": list(corrigidos.keys()),
        "status": aplicadas["status"],
        "faltando": faltando,
    }


def _reavaliar_faltando(atual: dict, correcoes: dict) -> list[str]:
    """Recheca os obrigatórios considerando as correções aplicadas.

    Percorre os TRÊS tipos de documento, não só a guia. Antes a função
    olhava apenas CAMPOS_OBRIGATORIOS[TipoDoc.GUIA], então uma correção
    num campo do comprovante do cliente não era reconhecida e a remessa
    continuava INCOMPLETA mesmo depois de corrigida.
    Só avalia os tipos que a remessa realmente tem — se não há
    comprovante do cliente anexado, os obrigatórios dele não contam.
    """
    valores = {**atual, **correcoes}
    faltando = []

    tipos_presentes = []
    if valores.get("caminho_guia"):
        tipos_presentes.append(TipoDoc.GUIA)
    if valores.get("caminho_comp_jadlog"):
        tipos_presentes.append(TipoDoc.COMP_JADLOG)
    if valores.get("caminho_comp_cliente"):
        tipos_presentes.append(TipoDoc.COMP_CLIENTE)

    mapa_campos = {
        "valor_guia": "valor_guia",
        "data_vencimento": "data_vencimento",
        "cnpj": "cnpj_guia",
        "numero_guia": "numero_guia",
        "valor_pago_jadlog": "valor_pago_jadlog",
        "data_pagamento_jadlog": "data_pagamento_jadlog",
        "valor_reembolso": "valor_reembolso_cliente",
        "data_reembolso": "data_reembolso_cliente",
    }
    for tipo in tipos_presentes:
        for campo in CAMPOS_OBRIGATORIOS.get(tipo, ()):
            chave = mapa_campos.get(campo, campo)
            if not valores.get(chave):
                faltando.append(NOMES_CAMPOS.get(campo, campo))
    return faltando


# ---------------------------------------------------------------------------
# FILA DE CONFERÊNCIA (ALIMENTA A TELA)
# ---------------------------------------------------------------------------
def listar_incompletas() -> list[dict]:
    """Lista as remessas que precisam de conferência."""
    with db.cursor() as cur:
        cur.execute(
            """SELECT numero_remessa, cliente, valor_guia, data_vencimento,
                      formato_guia, motivo_incompleta, campos_estado,
                      caminho_guia, caminho_comp_jadlog, caminho_comp_cliente,
                      data_atualizacao
               FROM reembolsos
               WHERE status = ?
               ORDER BY data_atualizacao DESC, id DESC""",
            (Status.INCOMPLETA,),
        )
        linhas = [dict(r) for r in cur.fetchall()]
    for linha in linhas:
        try:
            linha["campos_estado"] = json.loads(linha.get("campos_estado") or "{}")
        except json.JSONDecodeError:
            linha["campos_estado"] = {}
    return linhas


_CACHE_EXTRACAO: dict = {}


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


def detalhar_remessa(remessa: str) -> dict:
    """Devolve tudo que a tela precisa para uma remessa.

    Inclui os campos com estado, o texto do PDF de cada documento (para
    o usuário comparar e copiar), o motivo da falha e a lista de
    divergências em texto.
    """
    atual = db.buscar_por_remessa(remessa)
    if not atual:
        return {"ok": False, "motivo": "Remessa não encontrada"}

    estados = {}
    if atual.get("campos_estado"):
        try:
            estados = json.loads(atual["campos_estado"])
        except json.JSONDecodeError:
            estados = {}

    documentos = []
    for chave, tipo in (
        ("caminho_guia", TipoDoc.GUIA),
        ("caminho_comp_jadlog", TipoDoc.COMP_JADLOG),
        ("caminho_comp_cliente", TipoDoc.COMP_CLIENTE),
    ):
        caminho = atual.get(chave)
        if not caminho:
            continue
        p = Path(caminho)
        doc = {
            "arquivo": p.name,
            "tipo": tipo,
            "existe": p.is_file(),
            "estados": estados.get(p.name, {}),
            "texto": "",
        }
        if p.is_file():
            try:
                dados = _extrair_com_cache(p, tipo)
                doc["campos"] = {
                    k: v
                    for k, v in dados.items()
                    if k not in ("texto", "_rotulos", "estados")
                }
                doc["texto"] = dados.get("texto", "")
            except Exception as e:
                doc["erro"] = str(e)
        documentos.append(doc)

    return {
        "ok": True,
        "remessa": remessa,
        "status": atual.get("status"),
        "cliente": atual.get("cliente"),
        "formato_guia": atual.get("formato_guia"),
        "motivo_incompleta": atual.get("motivo_incompleta"),
        "campos": {
            "valor_guia": atual.get("valor_guia"),
            "data_vencimento": atual.get("data_vencimento"),
            "cnpj": atual.get("cnpj_guia"),
            "numero_guia": atual.get("numero_guia"),
            "valor_pago_jadlog": atual.get("valor_pago_jadlog"),
            "data_pagamento_jadlog": atual.get("data_pagamento_jadlog"),
            "valor_reembolso": atual.get("valor_reembolso_cliente"),
            "data_reembolso": atual.get("data_reembolso_cliente"),
        },
        "documentos": documentos,
        "divergencias": _divergencias_legiveis(atual),
    }


def reprocessar(remessa: str) -> dict:
    """Reprocessa uma remessa a partir da pasta original."""
    atual = db.buscar_por_remessa(remessa)
    if not atual:
        return {"ok": False, "motivo": "Remessa não encontrada"}

    caminho_guia = atual.get("caminho_guia")
    if not caminho_guia:
        return {"ok": False, "motivo": "Remessa sem caminho de guia gravado"}

    pasta = Path(caminho_guia).parent
    if not pasta.is_dir():
        return {"ok": False, "motivo": f"Pasta não encontrada: {pasta}"}

    log.info("Reprocessando remessa %s", remessa)
    return processar_remessa(pasta, remessa)


# ---------------------------------------------------------------------------
# PENDÊNCIAS (ALIMENTA A ABA REVISAR)
# ---------------------------------------------------------------------------
def _pendencia(
    remessa: str,
    tipo: str,
    descricao: str,
    campo: str | None = None,
    arquivo: str | None = None,
    detalhe: str | None = None,
) -> dict:
    """Monta uma linha de pendência para a tela."""
    return {
        "numero_remessa": remessa,
        "tipo_pendencia": tipo,
        "descricao": descricao,
        "campo": campo,
        "arquivo": arquivo,
        "detalhe": detalhe,
    }


def _pendencias_de_campo(registro: dict, estados: dict) -> list[dict]:
    """Pendências de campo obrigatório não lido ou de baixa confiança.

    Junta os estados de todos os documentos da remessa, mas o estado mais
    grave vence. Antes um update() simples fazia o último arquivo
    sobrescrever os anteriores: se a guia tinha o campo como ok e o
    comprovante como nao_lido, a pendência desaparecia da tela.

    v6 — só entram campos que são obrigatórios de algum tipo. CNPJ e
    demais campos informativos seguem gravados e visíveis, mas não
    geram pendência.
    """
    remessa = registro["numero_remessa"]
    pendencias = []

    # Funde respeitando a gravidade: nao_lido > baixa_confianca > ok
    mapa_estados = {}
    for arquivo, mapa in estados.items():
        if not isinstance(mapa, dict):
            continue
        for campo, estado in mapa.items():
            atual = mapa_estados.get(campo)
            if atual is None:
                mapa_estados[campo] = estado
                continue
            if GRAVIDADE_ESTADO.get(estado, 0) > GRAVIDADE_ESTADO.get(atual, 0):
                mapa_estados[campo] = estado

    for campo, estado in mapa_estados.items():
        if campo not in CAMPOS_COM_PENDENCIA:  # v6
            continue
        if estado == CAMPO_OK:
            continue
        if estado == CAMPO_BAIXA and _valor_corrobora_registro(registro, campo):
            continue
        nome = NOMES_CAMPOS.get(campo, campo)
        if estado == CAMPO_BAIXA:
            descricao = f"{nome}: lido com baixa confiança"
        else:
            descricao = f"{nome}: não encontrado"
        pendencias.append(
            _pendencia(
                remessa,
                PEND_CAMPO,
                descricao,
                campo=campo,
                detalhe=estado,
            )
        )
    return pendencias


def _pendencias_de_documento(registro: dict) -> list[dict]:
    """Pendências de documento ausente ou ilegível.

    O comprovante do cliente só é cobrado depois que a remessa saiu da
    espera. Enquanto o status é AGUARDANDO ou INCOMPLETA, a ausência
    dele é espera normal do pagamento, não erro.

    v7 — a exceção antes valia só para AGUARDANDO. Como a remessa com
    campo faltando passou a ficar INCOMPLETA, 665 remessas em espera
    normal entraram na fila cobrando um comprovante que ainda não
    existe. Agora as duas situações de espera são tratadas igual.
    """
    remessa = registro["numero_remessa"]
    status = registro.get("status")
    pendencias = []

    # Estados em que o cliente ainda não pagou: não cobrar o comprovante
    SEM_COBRAR_CLIENTE = (Status.AGUARDANDO, Status.INCOMPLETA)

    for chave, tipo, rotulo in DOCUMENTOS_OBRIGATORIOS:
        caminho = registro.get(chave)
        if (
            chave == "caminho_comp_cliente"
            and not caminho
            and status in SEM_COBRAR_CLIENTE
        ):
            continue
        if not caminho:
            pendencias.append(
                _pendencia(
                    remessa,
                    PEND_DOCUMENTO,
                    f"{rotulo}: não anexado",
                    detalhe="ausente",
                )
            )
            continue
        if not Path(caminho).is_file():
            pendencias.append(
                _pendencia(
                    remessa,
                    PEND_DOCUMENTO,
                    f"{rotulo}: arquivo não encontrado",
                    arquivo=Path(caminho).name,
                    detalhe="arquivo sumiu do disco",
                )
            )
    return pendencias


def _formatar_valor(v) -> str:
    """Formata um valor em reais para o texto da divergência."""
    if v is None:
        return "não lido"
    try:
        return (
            f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        )
    except (TypeError, ValueError):
        return str(v)


def _num(v):
    """Converte um valor em float. Devolve None quando nao e numero.

    O banco tem campo numerico com rotulo de PDF gravado dentro
    ('Valor da guia', 'Pago pela Jadlog'). Sem esta tolerancia, o
    float() direto levanta ValueError e derruba a aba de pendencias
    inteira por causa de uma remessa.
    """
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    # aceita 1.234,56 e 1234.56
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _pendencias_de_divergencia(registro: dict) -> list[dict]:
    """Pendências de valores e datas que não batem.

    O CNPJ NÃO entra aqui. Ele é somente leitura: aparece na planilha,
    mas não gera pendência e não vai para a fila de revisão.
    """
    remessa = registro["numero_remessa"]
    pendencias = []

    valor_guia = _num(registro.get("valor_guia"))
    valor_jadlog = _num(registro.get("valor_pago_jadlog"))
    valor_cliente = _num(registro.get("valor_reembolso_cliente"))

    if valor_guia is not None and valor_jadlog is not None:
        if abs(float(valor_guia) - float(valor_jadlog)) > TOLERANCIA_VALOR:
            pendencias.append(
                _pendencia(
                    remessa,
                    PEND_DIVERGENCIA,
                    f"Valor: guia {_formatar_valor(valor_guia)} "
                    f"x pago {_formatar_valor(valor_jadlog)}",
                    campo="valor_pago_jadlog",
                    detalhe="valor pago diferente do valor da guia",
                )
            )

    if valor_jadlog is not None and valor_cliente is not None:
        if abs(float(valor_jadlog) - float(valor_cliente)) > TOLERANCIA_VALOR:
            pendencias.append(
                _pendencia(
                    remessa,
                    PEND_DIVERGENCIA,
                    f"Reembolso: pago {_formatar_valor(valor_jadlog)} "
                    f"x reembolsado {_formatar_valor(valor_cliente)}",
                    campo="valor_reembolso",
                    detalhe="reembolso diferente do valor pago",
                )
            )

    data_pg = registro.get("data_pagamento_jadlog")
    data_reemb = registro.get("data_reembolso_cliente")
    _pg, _rb = _dt(data_pg), _dt(data_reemb)
    if _pg and _rb and _rb < _pg:
        pendencias.append(
            _pendencia(
                remessa,
                PEND_DIVERGENCIA,
                f"Data: reembolso {data_reemb} anterior ao pagamento {data_pg}",
                campo="data_reembolso",
                detalhe="data do reembolso anterior ao pagamento",
            )
        )
    return pendencias


def _pendencias_de_conciliacao(registro: dict) -> list[dict]:
    """Pendências de conciliação: status que exigem decisão humana."""
    remessa = registro["numero_remessa"]
    status = registro.get("status")
    pendencias = []

    if status == Status.REVISAO:
        pendencias.append(
            _pendencia(
                remessa,
                PEND_CONCILIACAO,
                "Conciliação em revisão manual",
                detalhe=registro.get("motivo_incompleta") or "score abaixo do mínimo",
            )
        )
    elif status in (Status.DIV_NF, Status.DIV_VALOR, Status.DIV_DATA):
        pendencias.append(
            _pendencia(
                remessa,
                PEND_CONCILIACAO,
                f"Divergência de conciliação: {status}",
                detalhe=registro.get("motivo_incompleta"),
            )
        )
    elif status == Status.DUPLICADO:
        pendencias.append(
            _pendencia(
                remessa,
                PEND_CONCILIACAO,
                "Remessa duplicada",
                detalhe="já existe outra remessa com os mesmos dados",
            )
        )
    return pendencias


def listar_pendencias() -> list[dict]:
    """Lista tudo que precisa de revisão, uma linha por pendência.

    Não é uma lista de remessas: é uma lista de PROBLEMAS. Uma remessa com
    dois problemas aparece em duas linhas, e a aba Revisar filtra por tipo
    para o usuário atacar um problema de cada vez.
    """
    marcadores = ",".join("?" for _ in STATUS_EM_REVISAO)
    with db.cursor() as cur:
        cur.execute(
            f"""SELECT * FROM reembolsos
                WHERE status IN ({marcadores})
                ORDER BY data_atualizacao DESC, id DESC""",
            STATUS_EM_REVISAO,
        )
        registros = [dict(r) for r in cur.fetchall()]

    pendencias = []
    for registro in registros:
        remessa = registro["numero_remessa"]

        estados = {}
        bruto = registro.get("campos_estado")
        if bruto:
            try:
                estados = json.loads(bruto)
            except json.JSONDecodeError:
                log.warning("campos_estado inválido em %s", remessa)

        itens = []
        itens.extend(_pendencias_de_campo(registro, estados))
        itens.extend(_pendencias_de_documento(registro))
        itens.extend(_pendencias_de_divergencia(registro))
        itens.extend(_pendencias_de_conciliacao(registro))

        if not itens:
            itens.append(
                _pendencia(
                    remessa,
                    PEND_CONCILIACAO,
                    f"Remessa em {registro.get('status')} sem pendência "
                    f"identificada — investigar status",
                    detalhe=registro.get("motivo_incompleta"),
                )
            )

        for item in itens:
            item["cliente"] = registro.get("cliente")
            item["valor_guia"] = registro.get("valor_guia")
            item["formato_guia"] = registro.get("formato_guia")
            item["status"] = registro.get("status")
        pendencias.extend(itens)

    log.info(
        "Pendências: %d item(ns) em %d remessa(s)",
        len(pendencias),
        len(registros),
    )
    return pendencias


def contar_pendencias() -> dict:
    """Conta as pendências por tipo, para os contadores do topo da tela."""
    contagem = {
        PEND_CAMPO: 0,
        PEND_DIVERGENCIA: 0,
        PEND_DOCUMENTO: 0,
        PEND_CONCILIACAO: 0,
    }
    for item in listar_pendencias():
        tipo = item["tipo_pendencia"]
        contagem[tipo] = contagem.get(tipo, 0) + 1
    return contagem


def _divergencias_legiveis(registro: dict) -> list[str]:
    """Monta a lista de divergências em texto, para a tela mostrar.

    O CNPJ não aparece aqui. Ele é somente leitura.
    """
    textos = []

    valor_guia = _num(registro.get("valor_guia"))
    valor_jadlog = _num(registro.get("valor_pago_jadlog"))
    valor_cliente = _num(registro.get("valor_reembolso_cliente"))

    if valor_guia is not None and valor_jadlog is not None:
        if abs(float(valor_guia) - float(valor_jadlog)) > TOLERANCIA_VALOR:
            textos.append(
                f"Valor da guia ({_formatar_valor(valor_guia)}) diferente do "
                f"valor pago pela Jadlog ({_formatar_valor(valor_jadlog)})."
            )

    if valor_jadlog is not None and valor_cliente is not None:
        if abs(float(valor_jadlog) - float(valor_cliente)) > TOLERANCIA_VALOR:
            textos.append(
                f"Valor pago pela Jadlog ({_formatar_valor(valor_jadlog)}) diferente "
                f"do reembolso do cliente ({_formatar_valor(valor_cliente)})."
            )

    data_pg = registro.get("data_pagamento_jadlog")
    data_reemb = registro.get("data_reembolso_cliente")
    _pg, _rb = _dt(data_pg), _dt(data_reemb)
    if _pg and _rb and _rb < _pg:
        textos.append(
            f"Data do reembolso ({data_reemb}) anterior à data do pagamento ({data_pg})."
        )
    return textos
