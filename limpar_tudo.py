"""Limpa pastas de remessa mandando para _quarentena SO duplicata comprovada.

PADRAO SEGURO: nada sai por nao ser documento ou por layout nao lido.
    SAI     mesmo sha256 de outro arquivo da MESMA pasta
    SAI     mesma assinatura lida do PDF
            (tipo + valor + numero_guia / nosso_numero / autenticacao / cnpj)
    FICA    TUDO o mais, inclusive:
              imagem, scan, arquivo sem extensao  -> "nao lido (preservado)"
              PDF de layout desconhecido          -> "layout nao lido"
              planilha (.xlsx .xlsm .xls .csv .ods), mesmo duplicada
              arquivo citado em caminho_* ou lotes.comprovante_caminho

OPCIONAL
    --limpar-nao-documento   move arquivo que nao e PDF nem planilha
                             Use so depois de conferir preservados.csv

TRAVAS
    dedupe sempre DENTRO da pasta (o comprovante agrupado existe em varias)
    pasta que ficaria sem guia aborta as movimentacoes
    nada e apagado: tudo vai para _quarentena/<remessa>/

USO
    python limpar_tudo.py                          # base inteira, relatorio
    python limpar_tudo.py --lote 1
    python limpar_tudo.py --pasta 18249200595902
    python limpar_tudo.py --lote 1 --aplicar
    python limpar_tudo.py --refazer
    python limpar_tudo.py --limpar-nao-documento --aplicar
"""

import argparse
import csv
import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path

logging.disable(logging.CRITICAL)

import database as db
from config import PASTA_ANEXOS_PADRAO, TipoDoc

QUAR = Path("_quarentena")
CACHE = Path("cache_limpeza.json")
CSV_OUT = Path("limpeza_geral.csv")
CSV_PRES = Path("preservados.csv")
PLANILHAS = {".xlsx", ".xlsm", ".xls", ".csv", ".ods"}
SUFIXO_COPIA = re.compile(r"_\d+$")


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def e_guia(tipo):
    n = str(tipo or "").upper()
    return n == str(TipoDoc.GUIA).upper() or "GUIA" in n


def e_desconhecido(tipo):
    if not tipo:
        return True
    n = str(tipo).upper()
    return n == str(TipoDoc.DESCONHECIDO).upper() or "DESCONHECID" in n


def protegidos_banco():
    out = set()
    try:
        with db.cursor() as c:
            c.execute("SELECT * FROM reembolsos")
            for r in c.fetchall():
                for k, v in dict(r).items():
                    if k.startswith("caminho_") and v:
                        try:
                            out.add(Path(str(v)).resolve())
                        except OSError:
                            pass
    except Exception:
        pass
    try:
        with db.cursor() as c:
            c.execute("SELECT comprovante_caminho AS c FROM lotes")
            for r in c.fetchall():
                v = dict(r).get("c")
                if v:
                    try:
                        out.add(Path(str(v)).resolve())
                    except OSError:
                        pass
    except Exception:
        pass
    return out


def assinatura(arq):
    """Le o CONTEUDO do PDF. Se nao conseguir ler, devolve vazio."""
    vazio = {"tipo": None, "valor": None, "sig": None}
    if arq.suffix.lower() != ".pdf":
        return vazio

    import pdf_reader
    from document_classifier import classificar

    try:
        tipo, _ = classificar(arq)
    except Exception:
        return vazio

    nome = str(tipo)
    valor, partes = None, ()
    try:
        if tipo == TipoDoc.GUIA:
            d = pdf_reader.extrair_por_tipo(arq, tipo)
            valor = d.get("valor_guia")
            partes = (dig(d.get("cnpj")), dig(d.get("numero_guia")))
        elif tipo == TipoDoc.COMP_JADLOG:
            d = pdf_reader.extrair_por_tipo(arq, tipo)
            valor = d.get("valor_pago_jadlog")
            partes = (dig(d.get("nosso_numero")), dig(d.get("autenticacao")))
        elif tipo == TipoDoc.COMP_CLIENTE:
            d = pdf_reader.extrair_por_tipo(arq, tipo)
            valor = d.get("valor_reembolso")
            partes = (dig(d.get("autenticacao")), dig(d.get("cnpj_pagador")))
    except Exception:
        pass

    valor = round(float(valor), 2) if valor else None
    sig = None
    if valor is not None and any(partes):
        sig = "|".join([nome, "%.2f" % valor] + [str(x) for x in partes])
    return {"tipo": nome, "valor": valor, "sig": sig}


def carregar():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gravar(c):
    try:
        CACHE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def info(arq, cache, pasta, refazer):
    st = arq.stat()
    bloco = cache.setdefault(pasta, {})
    e = bloco.get(arq.name)
    if not refazer and e and e.get("m") == st.st_mtime and e.get("s") == st.st_size:
        return e
    d = assinatura(arq)
    try:
        d["h"] = hashlib.sha256(arq.read_bytes()).hexdigest()[:20]
    except OSError:
        d["h"] = None
    d["m"], d["s"] = st.st_mtime, st.st_size
    bloco[arq.name] = d
    return d


def planejar(pasta, arqs, cache, refazer, prot, limpar_nao_doc):
    itens = []
    for a in arqs:
        d = info(a, cache, pasta, refazer)
        itens.append(
            {
                "arq": a,
                "tipo": d.get("tipo"),
                "valor": d.get("valor"),
                "sig": d.get("sig"),
                "h": d.get("h"),
                "prot": a.resolve() in prot,
                "acao": "manter",
                "motivo": "ok",
            }
        )

    for i in itens:
        ext = i["arq"].suffix.lower()
        if i["prot"]:
            i["motivo"] = "apontado pelo banco"
        elif ext in PLANILHAS:
            i["motivo"] = "planilha preservada"
        elif ext != ".pdf":
            if limpar_nao_doc:
                i["acao"], i["motivo"] = "quarentena", "nao e pdf nem planilha"
            else:
                i["motivo"] = "nao lido (preservado)"
        elif e_desconhecido(i["tipo"]):
            i["motivo"] = "layout nao lido (preservado)"
        else:
            i["motivo"] = "%s %s" % (i["tipo"], f(i["valor"]))

    cand = sorted(
        [
            i
            for i in itens
            if i["acao"] == "manter" and i["arq"].suffix.lower() not in PLANILHAS
        ],
        key=lambda i: (
            not i["prot"],
            bool(SUFIXO_COPIA.search(i["arq"].stem)),
            i["arq"].name,
        ),
    )

    vh, vs = {}, {}
    for i in cand:
        par = None
        if i["h"] and i["h"] in vh:
            par = vh[i["h"]]
        elif i["sig"] and i["sig"] in vs:
            par = vs[i["sig"]]
        if par:
            if i["prot"]:
                i["motivo"] += " | duplicata preservada"
            else:
                i["acao"] = "quarentena"
                i["motivo"] = "duplicata de %s" % par
            continue
        if i["h"]:
            vh[i["h"]] = i["arq"].name
        if i["sig"]:
            vs[i["sig"]] = i["arq"].name

    guias = [i for i in itens if e_guia(i["tipo"])]
    if guias and not any(i["acao"] == "manter" for i in guias):
        for i in itens:
            if i["acao"] == "quarentena":
                i["acao"] = "manter"
                i["motivo"] += " | abortado (pasta sem guia)"
    return itens


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--pasta")
    ap.add_argument("--lote", type=int)
    ap.add_argument("--refazer", action="store_true")
    ap.add_argument(
        "--limpar-nao-documento",
        action="store_true",
        help="move arquivo que nao e PDF nem planilha",
    )
    a = ap.parse_args()

    base = Path(PASTA_ANEXOS_PADRAO)
    if not base.is_dir():
        raise SystemExit("pasta base ausente: %s" % base)

    pastas = [
        p for p in sorted(base.iterdir()) if p.is_dir() and p.name != "_quarentena"
    ]

    if a.pasta:
        pastas = [p for p in pastas if p.name == a.pasta]
        if not pastas:
            raise SystemExit("pasta nao encontrada: %s" % a.pasta)

    if a.lote is not None:
        with db.cursor() as c:
            c.execute(
                "SELECT numero_remessa AS r FROM lote_remessas WHERE lote_id = ?",
                (a.lote,),
            )
            dentro = {dict(x)["r"] for x in c.fetchall()}
        pastas = [p for p in pastas if p.name in dentro]
        if not pastas:
            raise SystemExit("nenhuma pasta do lote %s" % a.lote)

    prot = protegidos_banco()
    cache = {} if a.refazer else carregar()

    modo = "so duplicata" if not a.limpar_nao_documento else "+ nao documento"
    print(
        "pastas: %d | protegidos no banco: %d | modo: %s"
        % (len(pastas), len(prot), modo)
    )

    linhas, preservados, pendentes = [], [], {}
    nao_lidos = 0

    for pasta in pastas:
        arqs = sorted(x for x in pasta.iterdir() if x.is_file())
        if not arqs:
            continue
        itens = planejar(
            pasta.name, arqs, cache, a.refazer, prot, a.limpar_nao_documento
        )

        for i in itens:
            if i["motivo"].startswith(("nao lido", "layout nao lido")):
                nao_lidos += 1
                preservados.append(
                    [
                        pasta.name,
                        i["arq"].name,
                        i["arq"].suffix or "sem ext",
                        i["arq"].stat().st_size,
                        i["motivo"],
                    ]
                )

        q = [i for i in itens if i["acao"] == "quarentena"]
        if not q:
            continue

        pendentes[pasta.name] = itens
        print("\n%s | %d arquivo(s), %d a sair" % (pasta.name, len(itens), len(q)))
        for i in sorted(itens, key=lambda x: (x["acao"], x["arq"].name)):
            marca = "SAI " if i["acao"] == "quarentena" else "fica"
            print(
                "  %s %-46s %-22s %8s  %s"
                % (
                    marca,
                    i["arq"].name[:46],
                    (i["tipo"] or "-")[:22],
                    f(i["valor"]),
                    i["motivo"],
                )
            )
            linhas.append(
                [
                    pasta.name,
                    i["arq"].name,
                    i["tipo"] or "-",
                    f(i["valor"]),
                    i["acao"],
                    i["motivo"],
                ]
            )

    gravar(cache)

    if linhas:
        with CSV_OUT.open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["pasta", "arquivo", "tipo", "valor", "acao", "motivo"])
            w.writerows(linhas)

    with CSV_PRES.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["pasta", "arquivo", "ext", "bytes", "motivo"])
        w.writerows(preservados)

    total = sum(1 for l in linhas if l[4] == "quarentena")
    print("\n" + "=" * 72)
    print("pastas com sobra: %d | a mover: %d" % (len(pendentes), total))
    print("preservados sem leitura: %d  -> %s" % (nao_lidos, CSV_PRES))
    print("detalhe: %s" % CSV_OUT)

    if not total:
        print("nada a fazer")
        return
    if not a.aplicar:
        print("NADA FOI MOVIDO. Use --aplicar")
        return

    agora = datetime.now().strftime("%H%M%S")
    movidos = 0
    for nome, itens in pendentes.items():
        d = QUAR / nome
        d.mkdir(parents=True, exist_ok=True)
        for i in itens:
            if i["acao"] != "quarentena":
                continue
            alvo = d / ("%s__%s" % (agora, i["arq"].name))
            try:
                i["arq"].rename(alvo)
                movidos += 1
                print("movido: %s/%s" % (nome, i["arq"].name))
            except OSError as e:
                print("falhou: %s/%s  %s" % (nome, i["arq"].name, e))

    print("\nmovidos: %d -> _quarentena/" % movidos)


if __name__ == "__main__":
    main()
