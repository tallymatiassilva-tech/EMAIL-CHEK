"""Compara guia e comprovante antes e depois de reprocessar. v1

DRY-RUN por padrao: simula o pipeline e NAO grava no banco.
Com --aplicar, reprocessa de verdade (grava e roda conciliacao).

COMO SIMULA SEM GRAVAR
    Usa as proprias funcoes do pipeline, na ordem do processar_remessa:
    _listar_documentos -> _separar_por_tipo -> _extrair_documento ->
    conferir_remessa -> _montar_registro.
    _montar_registro devolve o registro que seria gravado e nao escreve.

CACHE DE OCR
    Em dry-run a extracao fica em cache_comparacao.json por arquivo+mtime.
    Rodar de novo nao repete OCR. Em --aplicar o cache NAO e usado: a
    extracao roda de verdade, como em producao.

USO
    python comparar_reprocessamento.py
    python comparar_reprocessamento.py --csv comparacao.csv
    python comparar_reprocessamento.py --remessas 18121605216946
    python comparar_reprocessamento.py --aplicar
"""
import argparse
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
    for _n in ("", "ocr", "classifier", "pdf_reader"):
        logging.getLogger(_n).setLevel(logging.ERROR)
    logging.getLogger("pipeline").setLevel(logging.WARNING)
except Exception:
    pass

CACHE = Path("cache_comparacao.json")
TOL = 0.01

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

CAMPOS_COMPARA = (
    ("status", "status"),
    ("numero_guia", "numero guia"),
    ("valor_guia", "valor guia"),
    ("valor_pago_jadlog", "pago jadlog"),
    ("valor_reembolso_cliente", "reembolso"),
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


def brl(v):
    if v is None or v == "":
        return "-"
    n = num(v)
    if n is None:
        return "%r" % (v,)
    return ("%.2f" % n).replace(".", ",")


def nome(caminho):
    return Path(caminho).name if caminho else "(nenhum)"


# ---------------------------------------------------------------------------
# CACHE (apenas dry-run)
# ---------------------------------------------------------------------------
def carregar_cache():
    if CACHE.is_file():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def salvar_cache(c):
    try:
        CACHE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def instalar_cache(cache):
    orig_cls = pipeline.classificar
    orig_ext = pipeline._extrair_documento
    estat = {"cls": 0, "ext": 0, "hit": 0}

    def cls(caminho):
        chave = "cls|" + str(caminho)
        try:
            mt = caminho.stat().st_mtime
        except OSError:
            mt = 0
        hit = cache.get(chave)
        if hit and abs(hit.get("mtime", 0) - mt) < 1:
            estat["hit"] += 1
            return hit["tipo"], hit["confianca"]
        estat["cls"] += 1
        tipo, conf = orig_cls(caminho)
        cache[chave] = {"mtime": mt, "tipo": tipo, "confianca": conf}
        return tipo, conf

    def ext(item):
        caminho = item["caminho"]
        chave = "ext|" + str(caminho)
        try:
            mt = caminho.stat().st_mtime
        except OSError:
            mt = 0
        hit = cache.get(chave)
        if hit and abs(hit.get("mtime", 0) - mt) < 1:
            estat["hit"] += 1
            return {
                "caminho": caminho,
                "tipo": hit["tipo"],
                "confianca": hit["confianca"],
                "campos": hit["campos"],
                "estados": hit["estados"],
                "completo": hit["completo"],
                "formato": hit["formato"],
                "erro": hit["erro"],
            }
        estat["ext"] += 1
        doc = orig_ext(item)
        campos = {
            k: v for k, v in (doc.get("campos") or {}).items() if k != "texto"
        }
        cache[chave] = {
            "mtime": mt,
            "tipo": doc["tipo"],
            "confianca": doc.get("confianca"),
            "campos": campos,
            "estados": doc.get("estados") or {},
            "completo": doc.get("completo"),
            "formato": doc.get("formato"),
            "erro": doc.get("erro"),
        }
        return doc

    pipeline.classificar = cls
    pipeline._extrair_documento = ext
    return estat


# ---------------------------------------------------------------------------
# SIMULACAO
# ---------------------------------------------------------------------------
def simular(rem, reg):
    """Roda o pipeline sem gravar. Devolve (registro, docs, conf)."""
    pasta = Path(reg.get("caminho_guia") or "").parent
    if not pasta.is_dir():
        return None, [], None
    arquivos = pipeline._listar_documentos(pasta)
    if not arquivos:
        return None, [], None
    grupos = pipeline._separar_por_tipo(arquivos)
    docs = []
    for itens in grupos.values():
        for item in itens:
            docs.append(pipeline._extrair_documento(item))
    conf = pipeline.conferir_remessa(docs)
    novo = pipeline._montar_registro(rem, docs, conf)
    return novo, docs, conf


def candidatos(docs):
    """Guias e comprovantes com valor, para mostrar a evidencia."""
    guias, comps = [], []
    for d in docs:
        c = d.get("campos") or {}
        v = num(c.get("valor_guia"))
        if d["tipo"] == "GUIA_FISCAL":
            guias.append((Path(d["caminho"]).name, v, c.get("numero_guia")))
        elif v is not None:
            guias.append((Path(d["caminho"]).name, v, c.get("numero_guia")))
        vp = num(c.get("valor_pago_jadlog"))
        if vp is not None:
            comps.append((Path(d["caminho"]).name, vp, c.get("nosso_numero")))
    return guias, comps


def mudancas(antes, depois):
    fora = []
    if nome(antes.get("caminho_guia")) != nome(depois.get("caminho_guia")):
        fora.append("arquivo da guia")
    for campo, _ in CAMPOS_COMPARA:
        va, vd = antes.get(campo), depois.get(campo)
        if campo.startswith("valor_"):
            na, nd = num(va), num(vd)
            if na != nd:
                fora.append(campo)
        elif str(va or "") != str(vd or ""):
            fora.append(campo)
    if nome(antes.get("caminho_comp_jadlog")) != nome(depois.get("caminho_comp_jadlog")):
        fora.append("arquivo do comprovante")
    if nome(antes.get("caminho_comp_cliente")) != nome(depois.get("caminho_comp_cliente")):
        fora.append("arquivo do comprovante cliente")
    return fora


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--remessas", default="")
    ap.add_argument("--csv", default="")
    ap.add_argument("--sem-cache", action="store_true")
    a = ap.parse_args()

    alvos = [x.strip() for x in a.remessas.split(",") if x.strip()] or CASOS

    cache = None
    estat = None
    if not a.aplicar and not a.sem_cache:
        cache = carregar_cache()
        estat = instalar_cache(cache)
        print("cache: %d leitura(s) guardada(s)" % len(cache))

    print("modo: %s   remessas: %d"
          % ("APLICAR" if a.aplicar else "DRY-RUN", len(alvos)))
    print("=" * 80)

    linhas = []
    resumo = []

    for rem in alvos:
        antes = db.buscar_por_remessa(rem)
        if not antes:
            print("\n  %s  NAO ENCONTRADA no banco" % rem)
            continue
        if not antes.get("caminho_guia"):
            print("\n  %s  sem caminho_guia" % rem)
            continue

        novo, docs, conf = simular(rem, antes)

        print()
        print("  %s   %s" % (rem, (antes.get("tomador") or "")[:44]))
        print("  " + "-" * 76)
        print("  guia   %-34s" % nome(antes.get("caminho_guia")))
        print("  comp   %-34s" % nome(antes.get("caminho_comp_jadlog")))
        print()

        guias, comps = candidatos(docs)
        if len(guias) > 1:
            print("  guias na pasta:")
            for n, v, ng in guias:
                print("     %-34s R$ %-10s numero %s"
                      % (n[:34], brl(v), ng or "-"))
        if len(comps) > 1:
            print("  comprovantes Jadlog na pasta:")
            for n, v, nn in comps:
                print("     %-34s R$ %-10s nosso %s"
                      % (n[:34], brl(v), nn or "-"))
        if len(guias) > 1 or len(comps) > 1:
            print()

        if novo is None:
            print("  DEPOIS: nao foi possivel simular (pasta ilegivel)")
            continue

        for campo, rotulo in CAMPOS_COMPARA:
            va = "%-22s" % brl(antes.get(campo)) if campo.startswith("valor_") \
                else "%-22s" % str(antes.get(campo) or "-")[:22]
            vd = "%-22s" % brl(novo.get(campo)) if campo.startswith("valor_") \
                else "%-22s" % str(novo.get(campo) or "-")[:22]
            print("  %-16s antes %s  depois %s" % (rotulo[:16], va, vd))

        print("  %-16s antes %-34s" % ("arquivo guia", nome(antes.get("caminho_guia"))))
        print("  %-16s antes %-34s" % ("arquivo comp", nome(antes.get("caminho_comp_jadlog"))))
        print("  %-16s depois %-33s" % ("arquivo guia", nome(novo.get("caminho_guia"))))
        print("  %-16s depois %-33s" % ("arquivo comp", nome(novo.get("caminho_comp_jadlog"))))

        dif = mudancas(antes, novo)
        if dif:
            print()
            print("  >>> MUDARIA: %s" % ", ".join(dif))
            resumo.append((rem, "muda", ", ".join(dif)))
        else:
            print()
            print("  sem mudanca")
            resumo.append((rem, "igual", ""))

        linhas.append([
            rem,
            nome(antes.get("caminho_guia")),
            nome(antes.get("caminho_comp_jadlog")),
            brl(antes.get("valor_guia")),
            brl(antes.get("valor_pago_jadlog")),
            str(antes.get("status") or ""),
            nome(novo.get("caminho_guia")),
            nome(novo.get("caminho_comp_jadlog")),
            brl(novo.get("valor_guia")),
            brl(novo.get("valor_pago_jadlog")),
            str(novo.get("status") or ""),
            ", ".join(dif) if dif else "sem mudanca",
        ])

        if a.aplicar:
            try:
                pipeline.processar_remessa(
                    Path(antes["caminho_guia"]).parent, rem
                )
            except Exception as e:
                print("  ERRO ao reprocessar: %s: %s" % (type(e).__name__, e))

    print()
    print("=" * 80)
    print("RESUMO")
    print("=" * 80)
    mudam = [x for x in resumo if x[1] == "muda"]
    print("  remessas com mudanca : %d" % len(mudam))
    print("  remessas sem mudanca : %d" % (len(resumo) - len(mudam)))
    for rem, _, dif in mudam:
        print("     %s  %s" % (rem, dif))

    if estat:
        print()
        print("  OCR: %d classificacao(oes), %d extracao(oes), %d do cache"
              % (estat["cls"], estat["ext"], estat["hit"]))
        salvar_cache(cache)
        print("  cache gravado: %s (%d entrada(s))" % (CACHE.name, len(cache)))

    if a.csv:
        import csv
        with open(a.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([
                "remessa",
                "guia_antes", "comp_antes", "valor_guia_antes",
                "pago_antes", "status_antes",
                "guia_depois", "comp_depois", "valor_guia_depois",
                "pago_depois", "status_depois", "mudanca",
            ])
            w.writerows(linhas)
        print("  csv: %s" % a.csv)

    print()
    if a.aplicar:
        print("reprocessado e gravado no banco.")
    else:
        print("DRY-RUN: nada foi gravado. Use --aplicar para reprocessar.")


if __name__ == "__main__":
    main()
