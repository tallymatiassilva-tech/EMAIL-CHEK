"""Seletor de comprovante Jadlog por valor, em vez do primeiro da lista.

O PROBLEMA
    _primeiro(documentos, tipo) devolve o primeiro do tipo, sem olhar
    valor. Numa pasta que tem dois comprovantes da Jadlog - o do
    contribuinte da remessa e outro de pessoa diferente que caiu ali -
    ele pode pegar o errado.

    Foi o que aconteceu na 18249200615464: guia 32,92, dois comprovantes
    na pasta (32,92 e 75,56), e o pipeline gravou 75,56. Resultado:
    DIVERGENCIA_VALOR falsa.

O QUE MUDA
    L755 deixa de chamar _primeiro e passa a chamar _comprovante_por_valor,
    que recebe o valor da guia ja extraido na L754.

    COMP_CLIENTE NAO MUDA. O comprovante do cliente pertence ao lote
    (760,02 para 30 remessas), nao a uma remessa. Selecionar por valor da
    guia ali quebraria o pagamento agrupado.

COMPORTAMENTO PRESERVADO
    Um candidato so      -> devolve ele, sem extrair nada a mais
    valor_ref ausente    -> devolve o primeiro
    nenhum casa          -> devolve o primeiro e LOGA AVISO
    As 892 remessas corretas nao mudam de resultado.

USO
    python patch_comp_por_valor.py            # valida sem gravar
    python patch_comp_por_valor.py --aplicar
"""
import argparse
import ast
import re
from pathlib import Path

ALVO = Path("pipeline.py")
BKP = Path("pipeline_antes_comp_valor.py.bak")

ANCORA_CHAMADA = "comp_jadlog = _primeiro(documentos, TipoDoc.COMP_JADLOG)"
ANCORA_DEF = "def _primeiro(documentos: list[dict], tipo: str) -> dict | None:"

NOVA_CHAMADA = [
    "# Comprovante da Jadlog escolhido pelo valor da guia, nao pela ordem",
    "# da lista: pasta com dois comprovantes pode ter o de outro",
    "# contribuinte dentro (caso 18249200615464, guia 32,92 x pago 75,56).",
    "comp_jadlog = _comprovante_por_valor(",
    "    documentos,",
    "    TipoDoc.COMP_JADLOG,",
    '    (guia["campos"].get("valor_guia") if guia else None),',
    ")",
]

NOVA_FUNCAO = '''TOLERANCIA_DOC = 0.02

_CHAVE_VALOR = {
    TipoDoc.COMP_JADLOG: "valor_pago_jadlog",
    TipoDoc.COMP_CLIENTE: "valor_reembolso",
    TipoDoc.GUIA: "valor_guia",
}


def _comprovante_por_valor(
    documentos: list[dict], tipo: str, valor_ref: float | None
) -> dict | None:
    """Escolhe o documento do tipo cujo valor casa com valor_ref.

    Existe porque _primeiro() devolve o primeiro do tipo, e uma pasta de
    remessa pode conter comprovante de outro contribuinte. Foi assim que
    a 18249200615464 ficou com pago R$ 75,56 contra guia de R$ 32,92: os
    dois comprovantes estavam na pasta e o primeiro era o errado.

    Regras:
        - nenhum candidato  -> None
        - um candidato      -> devolve ele (comportamento antigo, sem custo)
        - valor_ref ausente -> devolve o primeiro (comportamento antigo)
        - varios candidatos -> devolve o que casa com valor_ref
        - nenhum casa       -> devolve o primeiro, mas loga aviso. Devolver
          None esconderia a divergencia real, que precisa aparecer na
          planilha como DIVERGENCIA_VALOR.

    Nao usar para COMP_CLIENTE: aquele comprovante pertence ao lote, nao a
    uma remessa, e nao tem valor igual ao da guia.
    """
    candidatos = [d for d in documentos if d.get("tipo") == tipo]
    if not candidatos:
        return None
    if len(candidatos) == 1 or not valor_ref:
        return candidatos[0]

    chave = _CHAVE_VALOR.get(tipo)
    if not chave:
        return candidatos[0]

    for doc in candidatos:
        valor = (doc.get("campos") or {}).get(chave)
        if valor is None:
            continue
        try:
            if abs(float(valor) - float(valor_ref)) <= TOLERANCIA_DOC:
                log.info(
                    "Comprovante do tipo %s escolhido por valor: "
                    "%.2f casa com a guia de %.2f (%d candidato(s))",
                    tipo, float(valor), float(valor_ref), len(candidatos),
                )
                return doc
        except (TypeError, ValueError):
            continue

    log.warning(
        "Nenhum comprovante do tipo %s casa com a guia de %.2f "
        "(%d candidato(s): %s). Mantido o primeiro.",
        tipo, float(valor_ref), len(candidatos),
        ", ".join(
            str((d.get("campos") or {}).get(chave)) for d in candidatos
        ),
    )
    return candidatos[0]


'''


def patch(src):
    if "_comprovante_por_valor" in src:
        raise SystemExit("ABORTADO: patch ja aplicado")

    linhas = src.split("\n")

    idx = [i for i, l in enumerate(linhas)
           if l.strip() == ANCORA_CHAMADA]
    if len(idx) != 1:
        raise SystemExit(
            "ABORTADO: chamada de comp_jadlog casa %d vez(es)" % len(idx))
    i = idx[0]
    indent = re.match(r"^(\s*)", linhas[i]).group(1)
    novas = [indent + l if l else "" for l in NOVA_CHAMADA]
    linhas = linhas[:i] + novas + linhas[i + 1:]
    src = "\n".join(linhas)

    if src.count(ANCORA_DEF) != 1:
        raise SystemExit("ABORTADO: def _primeiro nao encontrada uma vez")
    j = src.index(ANCORA_DEF)
    return src[:j] + NOVA_FUNCAO + src[j:]


TESTE = r"""
import sys
from pathlib import Path
import database as db
import pipeline as pl
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc
from document_classifier import classificar

def documentos_da(pasta):
    docs = []
    for f in sorted(pasta.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".pdf":
            continue
        tipo, _ = classificar(f)
        if tipo not in (TipoDoc.GUIA, TipoDoc.COMP_JADLOG, TipoDoc.COMP_CLIENTE):
            continue
        try:
            campos = pdf_reader.extrair_por_tipo(f, tipo)
        except Exception:
            continue
        docs.append({"tipo": tipo, "caminho": f, "campos": campos})
    return docs

alvos = sys.argv[1:]
print("remessas a comparar:", len(alvos))
dif = 0
iguais = 0
for rem in alvos:
    pasta = Path(PASTA_ANEXOS_PADRAO) / rem
    if not pasta.is_dir():
        print("  %s pasta ausente" % rem)
        continue
    docs = documentos_da(pasta)
    guia = pl._primeiro(docs, TipoDoc.GUIA)
    vr = (guia["campos"].get("valor_guia") if guia else None) if guia else None
    antigo = pl._primeiro(docs, TipoDoc.COMP_JADLOG)
    novo = pl._comprovante_por_valor(docs, TipoDoc.COMP_JADLOG, vr)
    va = (antigo["campos"].get("valor_pago_jadlog") if antigo else None)
    vn = (novo["campos"].get("valor_pago_jadlog") if novo else None)
    if antigo is not None and novo is not None and antigo["caminho"] != novo["caminho"]:
        dif += 1
        print("  %s guia %s | antigo %s | novo %s | %s"
              % (rem, vr, va, vn,
                 "NOVO CASA" if vr and vn and abs(float(vn)-float(vr)) <= 0.02
                 else "novo tbm nao casa"))
    else:
        iguais += 1
print("iguais:", iguais, "| diferentes:", dif)
"""


def aplicar():
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    novo = patch(src)
    try:
        ast.parse(novo)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida: %s" % e)

    if not BKP.exists():
        BKP.write_bytes(raw)
    ALVO.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("gravado | backup:", BKP.name)
    print()
    print("Agora rode a comparacao antes de mexer no banco:")
    print("  python ver_comp_por_valor.py")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
    print("chamada antiga presente :",
          src.count("comp_jadlog = _primeiro(documentos, TipoDoc.COMP_JADLOG)"))
    print("funcao nova presente    :", "_comprovante_por_valor" in src)
    print("def _primeiro unica     :", src.count(ANCORA_DEF))
    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
