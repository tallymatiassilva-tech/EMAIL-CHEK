"""Limpa a pasta da 18249200595902: fica o que pertence, o resto vai embora.

REGRAS
    - arquivo citado em coluna caminho_* do banco: nunca mexer
    - guia de valor != declarado: quarentena
    - comprovante Jadlog de valor != declarado: quarentena
    - comprovante do cliente (pagamento do lote): manter
    - duplicata por hash de um arquivo ja mantido: quarentena

USO
    python limpar_pasta_595902.py
    python limpar_pasta_595902.py --aplicar
"""

import argparse
import hashlib
import logging
import shutil
from datetime import datetime
from pathlib import Path

logging.disable(logging.CRITICAL)

import database as db

REM = "18249200595902"
LOTE = 1
TOL = 0.02
QUAR = Path("_quarentena")


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def declarado():
    with db.cursor() as cur:
        cur.execute(
            "SELECT valor_declarado FROM lote_remessas "
            "WHERE lote_id = ? AND numero_remessa = ?",
            (LOTE, REM),
        )
        r = cur.fetchone()
    if not r:
        raise SystemExit("sem valor declarado")
    return float(dict(r)["valor_declarado"])


def protegidos():
    with db.cursor() as cur:
        cur.execute("SELECT * FROM reembolsos WHERE numero_remessa = ?", (REM,))
        r = cur.fetchone()
    if not r:
        return set()
    out = set()
    for k, v in dict(r).items():
        if k.startswith("caminho_") and v:
            try:
                out.add(Path(str(v)).resolve())
            except OSError:
                pass
    return out


def analisar(arq):
    import pdf_reader
    from config import TipoDoc
    from document_classifier import classificar

    try:
        tipo, _ = classificar(arq)
    except Exception:
        return None, None
    valor = None
    try:
        if tipo == TipoDoc.GUIA:
            valor = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA).get("valor_guia")
        elif tipo == TipoDoc.COMP_JADLOG:
            valor = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_JADLOG).get(
                "valor_pago_jadlog"
            )
        elif tipo == TipoDoc.COMP_CLIENTE:
            valor = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_CLIENTE).get(
                "valor_reembolso"
            )
    except Exception:
        pass
    return tipo, (round(float(valor), 2) if valor else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    from config import PASTA_ANEXOS_PADRAO, TipoDoc

    pasta = Path(PASTA_ANEXOS_PADRAO) / REM
    if not pasta.is_dir():
        raise SystemExit("pasta ausente: %s" % pasta)

    alvo = declarado()
    prot = protegidos()

    itens = []
    for arq in sorted(pasta.glob("*.pdf")):
        tipo, valor = analisar(arq)
        try:
            h = hashlib.sha256(arq.read_bytes()).hexdigest()
        except OSError:
            h = ""
        itens.append(
            {
                "arq": arq,
                "tipo": tipo,
                "valor": valor,
                "hash": h,
                "protegido": arq.resolve() in prot,
                "acao": None,
            }
        )

    print("pasta %s | declarado %.2f" % (REM, alvo))
    print(
        "arquivos protegidos pelo banco:",
        [p.name for p in prot if p.parent == pasta.resolve()] or "nenhum",
    )

    for it in itens:
        if it["protegido"]:
            it["acao"] = "MANTER (banco)"
        elif it["tipo"] is None:
            it["acao"] = "MANTER (nao classificado)"
        elif it["tipo"] == TipoDoc.GUIA:
            it["acao"] = (
                "MANTER"
                if it["valor"] is not None and abs(it["valor"] - alvo) <= TOL
                else "QUARENTENA (guia de outra remessa)"
            )
        elif it["tipo"] == TipoDoc.COMP_JADLOG:
            it["acao"] = (
                "MANTER"
                if it["valor"] is not None and abs(it["valor"] - alvo) <= TOL
                else "QUARENTENA (comprovante de outra remessa)"
            )
        elif it["tipo"] == TipoDoc.COMP_CLIENTE:
            it["acao"] = "MANTER (pagamento do lote)"
        else:
            it["acao"] = "MANTER"

    itens.sort(key=lambda x: (not x["acao"].startswith("MANTER"), x["arq"].name))
    vistos = {}
    for it in itens:
        if it["acao"].startswith("MANTER"):
            if it["hash"] and it["hash"] in vistos:
                it["acao"] = "QUARENTENA (duplicata de %s)" % vistos[it["hash"]]
            else:
                if it["hash"]:
                    vistos[it["hash"]] = it["arq"].name

    print()
    for it in sorted(itens, key=lambda x: x["arq"].name):
        print(
            "  %-42s %-22s %8s  %s"
            % (
                it["arq"].name[:42],
                str(it["tipo"]).split(".")[-1][:22],
                f(it["valor"]),
                it["acao"],
            )
        )

    sair = [i for i in itens if i["acao"].startswith("QUARENTENA")]
    print()
    print("manter: %d | quarentenar: %d" % (len(itens) - len(sair), len(sair)))

    if not sair:
        print("nada a fazer")
        return
    if not a.aplicar:
        print("NADA FOI ALTERADO. Rode com --aplicar")
        return

    d = QUAR / REM
    d.mkdir(parents=True, exist_ok=True)
    for it in sair:
        alvo_dest = d / ("%s__%s" % (datetime.now().strftime("%H%M%S"), it["arq"].name))
        shutil.move(str(it["arq"]), str(alvo_dest))
        print("quarentena:", alvo_dest.name)

    restantes = sorted(x.name for x in pasta.glob("*.pdf"))
    print()
    print("restaram %d arquivo(s):" % len(restantes))
    for n in restantes:
        print("  ", n)


if __name__ == "__main__":
    main()
