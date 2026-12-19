"""Mostra o que muda no reprocessamento, com valores exatos. v1

LE SOMENTE. Usa o cache de OCR ja gravado, roda em segundos.

POR QUE EXISTE
    O comparar_reprocessamento.py diz QUAIS campos mudam, mas nao os
    valores. Sem eles nao da para distinguir melhoria, regressao ou
    simples diferenca de formato ('Valor da guia' x 220.7).

O QUE MOSTRA
    - cada campo alterado, com repr() do antes e do depois
    - todos os comprovantes Jadlog da pasta, com valor e nosso_numero
    - o motivo da conferencia (o que ficou faltando)

USO
    python ver_diferencas.py
"""
import json
import sys
from pathlib import Path

import database as db
import pipeline

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import logging
    for _n in ("", "ocr", "classifier", "pdf_reader", "pipeline"):
        logging.getLogger(_n).setLevel(logging.ERROR)
except Exception:
    pass

CACHE = Path("cache_comparacao.json")

CASOS = [
    "10087182446053",
    "18121605216946",
    "18156000695572",
    "18193600333593",
    "18198100377662",
    "18236200491051",
    "18249200617464",
    "18252200234120",
]

CAMPOS = (
    "status",
    "numero_guia",
    "valor_guia",
    "valor_pago_jadlog",
    "valor_reembolso_cliente",
    "data_pagamento_jadlog",
    "data_reembolso_cliente",
    "caminho_guia",
    "caminho_comp_jadlog",
    "caminho_comp_cliente",
)


def num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except (TypeError, ValueError):
        return None


def nome(v):
    return Path(str(v)).name if v else ""


def iguais(campo, a, b):
    if campo.startswith("valor_"):
        return num(a) == num(b)
    if campo.startswith("caminho_"):
        return nome(a) == nome(b)
    return str(a or "") == str(b or "")


def instalar_cache():
    if not CACHE.is_file():
        print("aviso: %s nao existe; a leitura vai demorar." % CACHE.name)
        return {}
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    orig = pipeline._extrair_documento

    def ext(item):
        caminho = item["caminho"]
        chave = "ext|" + str(caminho)
        try:
            mt = caminho.stat().st_mtime
        except OSError:
            mt = 0
        hit = cache.get(chave)
        if hit and abs(hit.get("mtime", 0) - mt) < 1:
            return {
                "caminho": caminho,
                "tipo": hit["tipo"],
                "confianca": hit.get("confianca"),
                "campos": hit.get("campos") or {},
                "estados": hit.get("estados") or {},
                "completo": hit.get("completo"),
                "formato": hit.get("formato"),
                "erro": hit.get("erro"),
            }
        return orig(item)

    pipeline._extrair_documento = ext
    return cache


def main():
    cache = instalar_cache()
    print("cache: %d entrada(s)" % len(cache))
    print("=" * 82)

    for rem in CASOS:
        antes = db.buscar_por_remessa(rem) or {}
        print()
        print("%s   %s" % (rem, (antes.get("tomador") or "")[:40]))
        print("-" * 82)

        pasta = Path(antes.get("caminho_guia") or "").parent
        if not pasta.is_dir():
            print("  pasta nao encontrada: %s" % pasta)
            continue

        arquivos = pipeline._listar_documentos(pasta)
        grupos = pipeline._separar_por_tipo(arquivos)
        docs = []
        for itens in grupos.values():
            for item in itens:
                docs.append(pipeline._extrair_documento(item))
        conf = pipeline.conferir_remessa(docs)
        novo = pipeline._montar_registro(rem, docs, conf)

        comps = []
        for d in docs:
            c = d.get("campos") or {}
            v = num(c.get("valor_pago_jadlog"))
            if v is not None:
                comps.append((nome(d["caminho"]), v, c.get("nosso_numero")))
        if comps:
            print("  comprovantes Jadlog na pasta:")
            for n, v, nn in comps:
                print("     %-38s R$ %-10.2f nosso %s"
                      % (n[:38], v, nn or "-"))

        mudou = 0
        for campo in CAMPOS:
            a = antes.get(campo)
            d = novo.get(campo)
            if iguais(campo, a, d):
                continue
            mudou += 1
            print("  %-26s ANTES  %r" % (campo, a))
            print("  %-26s DEPOIS %r" % ("", d))
        if not mudou:
            print("  sem diferenca nos campos comparados")

        print("  conferencia: completa=%s | %s"
              % (conf.get("completa"),
                 str(conf.get("motivo") or "-")[:64]))


if __name__ == "__main__":
    main()
