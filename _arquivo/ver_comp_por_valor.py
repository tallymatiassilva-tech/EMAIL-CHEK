"""Compara _primeiro x seletor por valor - sem depender do patch.

A logica do seletor esta replicada aqui de proposito: e possivel validar a
regra antes de gravar qualquer linha em pipeline.py. Se a regra se mostrar
errada neste teste, o pipeline nao precisa ser tocado.

4 desfechos por remessa:
    SELECAO ERRADA  mais de um comprovante, e existe um que casa com a guia
    BANCO VELHO     um comprovante so, e ele casa - valor do banco esta errado
    REAL            um comprovante so, e ele nao casa
    INCERTO         varios comprovantes, nenhum casa

Somente leitura.
"""
import logging
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
for nome in ("ocr", "classifier", "pdf_reader", "excel", "pipeline", "database"):
    logging.getLogger(nome).setLevel(logging.ERROR)
logging.getLogger().setLevel(logging.ERROR)

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc
from document_classifier import classificar

TOLERANCIA = 0.02
CHAVE_VALOR = {
    TipoDoc.COMP_JADLOG: "valor_pago_jadlog",
    TipoDoc.COMP_CLIENTE: "valor_reembolso",
    TipoDoc.GUIA: "valor_guia",
}
ALVO_ESPECIAL = "18249200615464"


def f(x):
    try:
        return "%.2f" % float(x)
    except (TypeError, ValueError):
        return "-"


def primeiro(docs, tipo):
    for d in docs:
        if d.get("tipo") == tipo:
            return d
    return None


def por_valor(docs, tipo, valor_ref):
    """Replica exata do seletor proposto no patch."""
    candidatos = [d for d in docs if d.get("tipo") == tipo]
    if not candidatos:
        return None, "sem candidato"
    if len(candidatos) == 1:
        return candidatos[0], "unico candidato"
    if not valor_ref:
        return candidatos[0], "sem valor de referencia"
    chave = CHAVE_VALOR.get(tipo)
    for doc in candidatos:
        valor = (doc.get("campos") or {}).get(chave)
        if valor is None:
            continue
        try:
            if abs(float(valor) - float(valor_ref)) <= TOLERANCIA:
                return doc, "casou por valor"
        except (TypeError, ValueError):
            continue
    return candidatos[0], "nenhum casou"


def documentos_da(pasta):
    docs = []
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            tipo, _ = classificar(arq)
        except Exception:
            continue
        if tipo not in (TipoDoc.GUIA, TipoDoc.COMP_JADLOG, TipoDoc.COMP_CLIENTE):
            continue
        try:
            campos = pdf_reader.extrair_por_tipo(arq, tipo)
        except Exception:
            continue
        docs.append({"tipo": tipo, "caminho": arq, "campos": campos})
    return docs


with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, valor_guia, valor_pago_jadlog FROM reembolsos "
        "WHERE valor_pago_jadlog IS NOT NULL AND valor_guia IS NOT NULL "
        "AND ABS(valor_pago_jadlog - valor_guia) > 0.02 "
        "ORDER BY numero_remessa")
    alvos = [dict(r) for r in cur.fetchall()]

print("=" * 74)
print("REMESSAS COM PAGO != GUIA: %d" % len(alvos))
print("=" * 74)

selecao, banco_velho, reais, incertos = [], [], [], []

for r in alvos:
    rem = r["numero_remessa"]
    pasta = Path(PASTA_ANEXOS_PADRAO) / rem
    if not pasta.is_dir():
        print("\n  %s -> PASTA AUSENTE" % rem)
        incertos.append(rem)
        continue

    docs = documentos_da(pasta)
    guia = primeiro(docs, TipoDoc.GUIA)
    vr = (guia["campos"] or {}).get("valor_guia") if guia else None
    cand = [d for d in docs if d.get("tipo") == TipoDoc.COMP_JADLOG]

    antigo = primeiro(docs, TipoDoc.COMP_JADLOG)
    va = (antigo["campos"] or {}).get("valor_pago_jadlog") if antigo else None
    novo, motivo = por_valor(docs, TipoDoc.COMP_JADLOG, vr)
    vn = (novo["campos"] or {}).get("valor_pago_jadlog") if novo else None

    try:
        casa = bool(vr and vn and abs(float(vn) - float(vr)) <= TOLERANCIA)
    except (TypeError, ValueError):
        casa = False

    print()
    print("  %s" % rem)
    print("    banco            : guia %s | pago %s"
          % (f(r["valor_guia"]), f(r["valor_pago_jadlog"])))
    print("    guia na pasta    : %s" % f(vr))
    print("    candidatos       : %d -> %s"
          % (len(cand), [f((d["campos"] or {}).get("valor_pago_jadlog"))
                         for d in cand]))
    print("    primeiro pegaria : %s" % f(va))
    print("    novo pegaria     : %s  (%s)" % (f(vn), motivo))

    if casa and len(cand) > 1:
        print("    -> SELECAO ERRADA: o seletor resolve")
        selecao.append(rem)
    elif casa and len(cand) == 1:
        print("    -> BANCO VELHO: o documento na pasta ja casa, reprocessar")
        banco_velho.append(rem)
    elif len(cand) <= 1:
        print("    -> DIVERGENCIA REAL: nada a corrigir na selecao")
        reais.append(rem)
    else:
        print("    -> INCERTO: varios comprovantes, nenhum casa")
        incertos.append(rem)

print()
print("=" * 74)
print("RESUMO")
print("=" * 74)
for titulo, lista in (("selecao errada (o patch resolve)", selecao),
                      ("banco velho (reprocessar)", banco_velho),
                      ("divergencia real", reais),
                      ("incerto", incertos)):
    print("  %-34s %d %s" % (titulo, len(lista), lista if lista else ""))

print()
print("=" * 74)
print("CONFERENCIA DO CASO %s" % ALVO_ESPECIAL)
print("=" * 74)
if ALVO_ESPECIAL in [x for x in
                     selecao + banco_velho + reais + incertos]:
    print("  esta na lista das %d" % len(alvos))
else:
    reg = db.buscar_por_remessa(ALVO_ESPECIAL) or {}
    print("  NAO esta na lista das %d, mas o registro tem:" % len(alvos))
    print("    status            :", reg.get("status"))
    print("    valor_guia        :", reg.get("valor_guia"))
    print("    valor_pago_jadlog :", reg.get("valor_pago_jadlog"))
    print("  -> se os dois valores acima existem e diferem, o filtro")
    print("     deveria ter pego. Vale checar o tipo das colunas.")
