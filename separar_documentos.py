"""Separa os documentos da Franciele da pasta do Marlon e corrige a remessa.

DIAGNOSTICO
    A pasta 18249200615464 tem 10 PDFs = 5 documentos em 2 copias:
      guia MARLON             R$ 32,92  cnpj 04200198000108
      comp. Jadlog MARLON     R$ 32,92  <- o correto desta remessa
      guia FRANCIELE          R$ 75,56  cnpj 28925853000153
      comp. Jadlog FRANCIELE  R$ 75,56
      transferencia BB        R$ 760,02  (comprovante do lote)

    A DIVERGENCIA_VALOR veio de _primeiro(COMP_JADLOG) ter escolhido o
    comprovante da FRANCIELE (75,56) em vez do MARLON (32,92).

    Os NOMES enganam: SANTOS2_1.pdf e SANTOS2_2.pdf sao do Marlon (32,92),
    enquanto SANTOS2.pdf e SANTOS2_3.pdf sao da Franciele (75,56). Por isso
    a separacao e por CONTEUDO, nunca por nome.

O QUE FAZ
    1. Classifica cada PDF e identifica o dono (guia por CNPJ,
       comprovante Jadlog por valor da guia correspondente)
    2. Move os documentos da Franciele para a subpasta _outro_cliente
       (o pipeline ignora subpasta, entao eles saem da leitura)
    3. Corrige valor_pago_jadlog e caminho_comp_jadlog na remessa
    4. NAO mexe no lote: a remessa e do Marlon e fica vinculada
    5. Opcional: --marcar-agrupado muda o status para PAGAMENTO_AGRUPADO

USO
    python separar_documentos.py            # mostra, nao grava
    python separar_documentos.py --aplicar
    python separar_documentos.py --aplicar --marcar-agrupado
"""
import argparse
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, Status, TipoDoc
from document_classifier import classificar

REMESSA = "18249200615464"
CNPJ_MARLON = "04200198000108"
CNPJ_FRANCIELE = "28925853000153"
QUARENTENA = "_outro_cliente"
NOMES = {CNPJ_MARLON: "MARLON", CNPJ_FRANCIELE: "FRANCIELE"}


def dig(c):
    return "".join(ch for ch in str(c or "") if ch.isdigit())


def caminho_banco():
    for p in (Path("data/reembolsos.db"), Path("reembolsos.db")):
        if p.is_file():
            return p
    return None


def analisar(pasta):
    """Classifica cada PDF e devolve tipo, dono e valor."""
    docs = []
    for f in sorted(pasta.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".pdf":
            continue
        h = hashlib.sha256(f.read_bytes()).hexdigest()[:12]
        tipo, score = classificar(f)
        cnpj = valor = data_pg = None
        if tipo == TipoDoc.GUIA:
            d = pdf_reader.extrair_por_tipo(f, TipoDoc.GUIA)
            cnpj = dig(d.get("cnpj"))
            valor = d.get("valor_guia")
        elif tipo == TipoDoc.COMP_JADLOG:
            d = pdf_reader.extrair_por_tipo(f, TipoDoc.COMP_JADLOG)
            valor = d.get("valor_pago_jadlog")
            data_pg = d.get("data_pagamento_jadlog")
        elif tipo == TipoDoc.COMP_CLIENTE:
            d = pdf_reader.extrair_por_tipo(f, TipoDoc.COMP_CLIENTE)
            valor = d.get("valor_reembolso")
        docs.append({
            "arquivo": f, "nome": f.name, "tipo": tipo, "cnpj": cnpj,
            "valor": float(valor) if valor else None, "data_pg": data_pg,
            "hash": h, "dono": "?",
        })

    # Guia define o dono pelo CNPJ
    nome_por_valor = {}
    for d in docs:
        if d["tipo"] == TipoDoc.GUIA and d["cnpj"] in NOMES:
            d["dono"] = NOMES[d["cnpj"]]
            if d["valor"]:
                nome_por_valor[round(d["valor"], 2)] = d["dono"]

    # Comprovante Jadlog: mesmo valor da guia -> mesmo dono
    for d in docs:
        if d["tipo"] == TipoDoc.COMP_JADLOG and d["valor"]:
            d["dono"] = nome_por_valor.get(round(d["valor"], 2), "?")

    # Comprovante do cliente: pertence ao lote, nao a um contribuinte
    for d in docs:
        if d["tipo"] == TipoDoc.COMP_CLIENTE:
            d["dono"] = "LOTE"
    return docs


def relatorio(docs):
    print("=" * 70)
    print("DOCUMENTOS DA PASTA %s" % REMESSA)
    print("=" * 70)
    unicos = {}
    for d in docs:
        unicos.setdefault(d["hash"], d)
    print("  %d arquivo(s) = %d documento(s) distinto(s)"
          % (len(docs), len(unicos)))
    print()
    for d in sorted(unicos.values(), key=lambda x: (x["dono"], x["tipo"])):
        v = ("R$ %.2f" % d["valor"]) if d["valor"] else "-"
        print("  %-9s %-24s %-10s %s"
              % (d["dono"], d["tipo"], v, d["nome"][:40]))

    print()
    print("=" * 70)
    print("PLANO")
    print("=" * 70)
    mover = [d for d in docs if d["dono"] == "FRANCIELE"]
    ficar = [d for d in docs if d["dono"] != "FRANCIELE"]
    print("  ficam na pasta : %d arquivo(s)" % len(ficar))
    for d in ficar:
        print("     %-38s %-9s" % (d["nome"][:38], d["dono"]))
    print("  vao para %s : %d arquivo(s)" % (QUARENTENA, len(mover)))
    for d in mover:
        print("     %-38s %-9s" % (d["nome"][:38], d["dono"]))

    comp_marlon = next((d for d in docs
                        if d["tipo"] == TipoDoc.COMP_JADLOG
                        and d["dono"] == "MARLON"), None)
    return mover, ficar, comp_marlon


def valor_75_56():
    """A guia de 75,56 da Franciele tem remessa no banco?"""
    with db.cursor() as cur:
        cur.execute(
            "SELECT numero_remessa, status, cnpj_cliente, valor_guia "
            "FROM reembolsos WHERE ABS(COALESCE(valor_guia,0) - 75.56) < 0.02")
        return cur.fetchall()


def aplicar(docs, mover, comp_marlon, marcar_agrupado):
    destino = Path(PASTA_ANEXOS_PADRAO) / REMESSA / QUARENTENA
    destino.mkdir(exist_ok=True)

    bk = caminho_banco()
    if bk:
        alvo = bk.with_name("%s_antes_separar_%s%s"
                            % (bk.stem,
                               datetime.now().strftime("%Y%m%d_%H%M%S"),
                               bk.suffix))
        shutil.copy2(bk, alvo)
        print("backup:", alvo.name)

    for d in mover:
        origem = d["arquivo"]
        if not origem.is_file():
            continue
        alvo = destino / origem.name
        n = 1
        while alvo.exists():
            alvo = destino / ("%s_%d%s" % (origem.stem, n, origem.suffix))
            n += 1
        shutil.move(str(origem), str(alvo))
        print("  movido: %s" % origem.name)

    campos = {}
    if comp_marlon:
        campos["caminho_comp_jadlog"] = str(comp_marlon["arquivo"])
        campos["valor_pago_jadlog"] = comp_marlon["valor"]
        if comp_marlon["data_pg"]:
            campos["data_pagamento_jadlog"] = comp_marlon["data_pg"]
        print("  valor_pago_jadlog = %.2f (%s)"
              % (comp_marlon["valor"], comp_marlon["nome"]))

    if marcar_agrupado:
        campos["status"] = Status.AGRUPADO
        campos["motivo_incompleta"] = (
            "Pagamento agrupado: comprovante de R$ 760,02 cobre 30 remessas "
            "do lote 1. Guia R$ 32,92 paga por R$ 32,92.")
        print("  status -> %s" % Status.AGRUPADO)

    if not campos:
        return
    campos["data_atualizacao"] = datetime.now().isoformat(timespec="seconds")
    with db.cursor() as cur:
        sets = ", ".join("%s=?" % k for k in campos)
        cur.execute("UPDATE reembolsos SET %s WHERE numero_remessa=?" % sets,
                    list(campos.values()) + [REMESSA])
    print("  remessa atualizada")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--marcar-agrupado", action="store_true")
    a = ap.parse_args()

    pasta = Path(PASTA_ANEXOS_PADRAO) / REMESSA
    docs = analisar(pasta)
    mover, ficar, comp_marlon = relatorio(docs)

    print()
    print("=" * 70)
    print("A GUIA DE R$ 75,56 DA FRANCIELE TEM DESTINO?")
    print("=" * 70)
    achadas = valor_75_56()
    if achadas:
        for r in achadas:
            print("  %-16s %-22s guia %s"
                  % (r["numero_remessa"], r["status"], r["valor_guia"]))
    else:
        print("  nenhuma remessa com valor_guia 75,56 no banco")
        print("  -> o documento nao tem remessa de destino hoje.")
        print("  -> fica em %s ate alguem identificar de quem e." % QUARENTENA)

    print()
    print("=" * 70)
    print("DEPOIS DA SEPARACAO")
    print("=" * 70)
    restantes = [d for d in docs if d["dono"] != "FRANCIELE"]
    comp = [d for d in restantes if d["tipo"] == TipoDoc.COMP_JADLOG]
    print("  comprovantes Jadlog na pasta: %d" % len(comp))
    if comp:
        print("  valor(is): %s" % sorted({d["valor"] for d in comp}))
        print("  _primeiro() vai pegar: %.2f" % comp[0]["valor"])

    print()
    if not a.aplicar:
        print("nada gravado. Rode com --aplicar.")
    else:
        print("=" * 70)
        print("APLICANDO")
        print("=" * 70)
        aplicar(docs, mover, comp_marlon, a.marcar_agrupado)

        print()
        print("=" * 70)
        print("CONFERENCIA")
        print("=" * 70)
        reg = db.buscar_por_remessa(REMESSA) or {}
        print("  status              :", reg.get("status"))
        print("  valor_guia          :", reg.get("valor_guia"))
        print("  valor_pago_jadlog   :", reg.get("valor_pago_jadlog"))
        print("  comp_jadlog         :", Path(
            reg.get("caminho_comp_jadlog") or "").name)
        with db.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM lote_remessas "
                        "WHERE numero_remessa = ?", (REMESSA,))
            print("  ainda no lote       :", cur.fetchone()["n"] > 0)
        pdfs = [f.name for f in (pasta).iterdir()
                if f.is_file() and f.suffix.lower() == ".pdf"]
        print("  pdfs na pasta       :", len(pdfs))
