"""Aceita valor de reembolso lido por fallback quando corrobora a referencia.

REGRA
    BAIXA nao reprova o valor_reembolso quando o valor bate com o pago pela
    Jadlog ou com o valor da guia. NAO_LIDO continua reprovando. Valor que
    nao corrobora continua reprovando. Sem referencia, continua reprovando.

ALVOS EM pipeline.py
    1. _campos_faltando       - aceita BAIXA corroborado
    2. _motivo_incompleta     - usa a mesma regra no texto da tela
    3. conferir_remessa       - calcula as referencias uma vez por remessa
    4. _pendencias_de_campo   - nao lista pendencia de valor corroborado

USO
    python patch_valor_fallback.py            # dry-run
    python patch_valor_fallback.py --aplicar  # grava
"""
import argparse
import ast
from pathlib import Path

ALVO = Path("pipeline.py")
BACKUP = Path("pipeline_antes_valor_fallback.py.bak")

HELPERS = """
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
    \"\"\"Converte para float sem estourar. None quando nao da.\"\"\"
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _corrobora(valor, referencias) -> bool:
    \"\"\"Diz se o valor bate com alguma referencia, dentro da tolerancia.\"\"\"
    a = _numero(valor)
    if a is None:
        return False
    for referencia in referencias or ():
        b = _numero(referencia)
        if b is not None and abs(a - b) <= TOLERANCIA_VALOR:
            return True
    return False


def _referencias_valor(documentos: list) -> list:
    \"\"\"Valores de comparacao: pago pela Jadlog e valor da guia.\"\"\"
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
    \"\"\"Diz se o estado do campo ja satisfaz a exigencia do tipo.\"\"\"
    if estado == CAMPO_OK:
        return True
    if estado != CAMPO_BAIXA:
        return False
    chave = _CHAVE_EXTRAIDA.get(campo)
    if not chave:
        return False
    return _corrobora((campos or {}).get(chave), referencias)


def _valor_corrobora_registro(registro: dict, campo: str) -> bool:
    \"\"\"Mesma regra sobre uma linha do banco, para a lista de pendencias.\"\"\"
    chave = _CHAVE_BANCO.get(campo)
    if not chave:
        return False
    return _corrobora(
        registro.get(chave),
        (registro.get("valor_pago_jadlog"), registro.get("valor_guia")),
    )


"""

ANTIGO_CAMPOS = '''def _campos_faltando(documento: dict) -> list[str]:
    """Lista os campos obrigatórios que não estão OK."""
    tipo = documento["tipo"]
    obrigatorios = CAMPOS_OBRIGATORIOS.get(tipo, ())
    estados = documento.get("estados", {})
    faltando = []
    for campo in obrigatorios:
        if estados.get(campo) != CAMPO_OK:
            faltando.append(campo)
    return faltando'''

NOVO_CAMPOS = '''def _campos_faltando(documento: dict, referencias=None) -> list[str]:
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
    return faltando'''

ANTIGO_MOTIVO_SIG = "def _motivo_incompleta(documento: dict) -> str:"
NOVO_MOTIVO_SIG = "def _motivo_incompleta(documento: dict, referencias=None) -> str:"

ANTIGO_MOTIVO_CALL = '''    faltando = _campos_faltando(documento)
    if not faltando:
        return ""'''

NOVO_MOTIVO_CALL = '''    faltando = _campos_faltando(documento, referencias)
    if not faltando:
        return ""'''

ANTIGO_REF = '''    faltando = []
    motivos = []
    formato_guia = None

    # v5 — a guia é pré-requisito de tudo.'''

NOVO_REF = '''    faltando = []
    motivos = []
    formato_guia = None
    referencias_valor = _referencias_valor(documentos)

    # v5 — a guia é pré-requisito de tudo.'''

ANTIGO_CHAMADA = "        campos_faltando = _campos_faltando(doc)"
NOVO_CHAMADA = "        campos_faltando = _campos_faltando(doc, referencias_valor)"

ANTIGO_MOTIVO_CHAMADA = (
    '        motivos.append(f"{doc[\'caminho\'].name}: {_motivo_incompleta(doc)}")'
)
NOVO_MOTIVO_CHAMADA = (
    '        motivos.append(\n'
    '            f"{doc[\'caminho\'].name}: {_motivo_incompleta(doc, referencias_valor)}"\n'
    '        )'
)

ANTIGO_PEND = '''        if campo not in CAMPOS_COM_PENDENCIA:  # v6
            continue
        if estado == CAMPO_OK:
            continue'''

NOVO_PEND = '''        if campo not in CAMPOS_COM_PENDENCIA:  # v6
            continue
        if estado == CAMPO_OK:
            continue
        if estado == CAMPO_BAIXA and _valor_corrobora_registro(registro, campo):
            continue'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pipeline.py nao esta nesta pasta.")

    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_estado_satisfaz" in src:
        raise SystemExit("ABORTADO: pipeline.py ja tem o patch aplicado.")
    for exigido in ("TOLERANCIA_VALOR", "TipoDoc", "CAMPO_BAIXA", "CAMPO_OK"):
        if exigido not in src:
            raise SystemExit("ABORTADO: %s nao encontrado em pipeline.py" % exigido)

    trocas, falhas = [], []

    def trocar(nome, antigo, novo):
        nonlocal src
        n = src.count(antigo)
        if n != 1:
            falhas.append("%s: %d ocorrencia(s), esperado 1" % (nome, n))
            return
        src = src.replace(antigo, novo, 1)
        trocas.append(nome)

    ancora = "def _campos_faltando(documento: dict) -> list[str]:"
    if ancora in src:
        i = src.index(ancora)
        src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]
        trocas.append("helpers inseridos")
    else:
        falhas.append("ancora dos helpers nao encontrada")

    trocar("_campos_faltando", ANTIGO_CAMPOS, NOVO_CAMPOS)
    trocar("_motivo_incompleta: assinatura", ANTIGO_MOTIVO_SIG, NOVO_MOTIVO_SIG)
    trocar("_motivo_incompleta: chamada interna", ANTIGO_MOTIVO_CALL, NOVO_MOTIVO_CALL)
    trocar("conferir_remessa: referencias", ANTIGO_REF, NOVO_REF)
    trocar("conferir_remessa: _campos_faltando", ANTIGO_CHAMADA, NOVO_CHAMADA)
    trocar("conferir_remessa: _motivo_incompleta", ANTIGO_MOTIVO_CHAMADA, NOVO_MOTIVO_CHAMADA)
    trocar("_pendencias_de_campo", ANTIGO_PEND, NOVO_PEND)

    if falhas:
        print("PATCH NAO APLICADO")
        for f in falhas:
            print("  -", f)
        print()
        print("trocas que deram certo antes de parar:", ", ".join(trocas) or "nenhuma")
        raise SystemExit(1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        print("ABORTADO: sintaxe invalida apos o patch:", e)
        raise SystemExit(1)

    print("trocas aplicadas:")
    for t in trocas:
        print("  -", t)
    print()

    if not a.aplicar:
        print("dry-run: nada gravado. Rode com --aplicar para gravar.")
        return

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(
        src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8")
    )
    print("pipeline.py gravado")
    print("backup:", BACKUP)


if __name__ == "__main__":
    main()
