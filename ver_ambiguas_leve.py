"""Detecta guias ambiguas em um lote, com cache em disco. Somente leitura.

POR QUE ESTA VERSAO E RAPIDA
    1. Cache em cache_guias.json: pasta ja lida nao passa por OCR de novo.
       A segunda execucao e imediata.
    2. Logging desligado: as linhas de OCR nao vao para o terminal.
    3. Uma linha por remessa, nada de tabela gigante.
    4. --limite N processa so N pastas por execucao, para nao travar.

VEREDITOS (por VALORES distintos, nao por numero de arquivos)
    OK                uma guia distinta, valor bate o declarado
    COPIA             varias guias, todas com o mesmo valor, igual ao declarado
    CORRIGIVEL        mais de um valor distinto e o declarado esta entre eles
    SEM GUIA DO VALOR varios valores, nenhum bate o declarado
    VALOR ERRADO      uma guia distinta, mas diferente do declarado
    SEM GUIA          nenhuma guia legivel na pasta

USO
    python ver_ambiguas_leve.py
    python ver_ambiguas_leve.py --limite 10
    python ver_ambiguas_leve.py --refazer
    python ver_ambiguas_leve.py --lote 2
"""

import argparse
import csv
import json
import logging
import re
from collections import Counter
from pathlib import Path

logging.disable(logging.CRITICAL)

import database as db

TOL = 0.02
CACHE = Path("cache_guias.json")
CSV = Path("ambiguas.csv")


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def carregar_cache():
    if not CACHE.is_file():
        return {}
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gravar_cache(cache):
    try:
        CACHE.write_text(
            json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    except OSError as e:
        print("  aviso: nao consegui gravar o cache: %s" % e)


def ler_pasta(numero):
    import pdf_reader
    from config import PASTA_ANEXOS_PADRAO, TipoDoc
    from document_classifier import classificar

    pasta = Path(PASTA_ANEXOS_PADRAO) / numero
    if not pasta.is_dir():
        return {"existe": False, "guias": []}

    vistos, guias = set(), []
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            if classificar(arq)[0] != TipoDoc.GUIA:
                continue
            d = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA)
        except Exception:
            continue
        v = d.get("valor_guia")
        if not v:
            continue
        assin = (
            dig(d.get("cnpj")),
            str(d.get("numero_guia") or ""),
            round(float(v), 2),
            str(d.get("data_vencimento") or ""),
        )
        if assin in vistos:
            continue
        vistos.add(assin)
        guias.append(
            {
                "arq": arq.name,
                "valor": round(float(v), 2),
                "cnpj": assin[0],
                "numero_guia": d.get("numero_guia"),
            }
        )
    return {"existe": True, "guias": guias}


def veredito(guias, alvo):
    if not guias:
        return "SEM GUIA", []
    valores = sorted({g["valor"] for g in guias})
    bate = [v for v in valores if abs(v - alvo) <= TOL]
    if len(valores) == 1:
        if bate:
            return ("OK" if len(guias) == 1 else "COPIA"), valores
        return "VALOR ERRADO", valores
    if bate:
        return "CORRIGIVEL", valores
    return "SEM GUIA DO VALOR", valores


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lote", type=int, default=1)
    ap.add_argument(
        "--limite",
        type=int,
        default=0,
        help="processa no maximo N pastas nesta execucao",
    )
    ap.add_argument("--refazer", action="store_true", help="ignora o cache")
    a = ap.parse_args()

    with db.cursor() as cur:
        cur.execute(
            "SELECT l.numero_remessa, l.valor_declarado, r.cnpj_cliente, "
            "r.cliente FROM lote_remessas l "
            "JOIN reembolsos r ON r.numero_remessa = l.numero_remessa "
            "WHERE l.lote_id = ? ORDER BY l.numero_remessa",
            (a.lote,),
        )
        remessas = [dict(r) for r in cur.fetchall()]

    if not remessas:
        raise SystemExit("lote %d sem remessas" % a.lote)

    clientes = {(r["cnpj_cliente"] or "?", r["cliente"] or "") for r in remessas}
    print(
        "lote %d | %d remessas | %d cliente(s)" % (a.lote, len(remessas), len(clientes))
    )
    if len(clientes) == 1:
        cnpj, nome = next(iter(clientes))
        print("  cliente unico: %s (%s)" % (nome[:40], cnpj))
        print("  -> checar CNPJ nao detecta divergencia entre remessas dele")

    cache = {} if a.refazer else carregar_cache()
    feitos = 0
    linhas = []

    for i, r in enumerate(remessas, 1):
        rem = r["numero_remessa"]
        alvo = float(r["valor_declarado"] or 0)

        if rem in cache:
            dados = cache[rem]
        else:
            if a.limite and feitos >= a.limite:
                print(
                    "[%d/%d] limite atingido - rode de novo para continuar"
                    % (i - 1, len(remessas))
                )
                break
            print("[%d/%d] lendo %s ..." % (i, len(remessas), rem), flush=True)
            try:
                dados = ler_pasta(rem)
            except Exception as e:
                dados = {"existe": False, "guias": [], "erro": str(e)}
            cache[rem] = dados
            gravar_cache(cache)
            feitos += 1

        guias = dados.get("guias") or []
        v, valores = veredito(guias, alvo)
        lista = ",".join(f(x) for x in valores) if valores else "-"
        linhas.append([rem, f(alvo), lista, v, len(guias), dados.get("existe")])
        print("  %-16s %9s  %-18s %s" % (rem, f(alvo), lista, v), flush=True)

    if linhas:
        with CSV.open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(
                [
                    "remessa",
                    "declarado",
                    "valores",
                    "veredito",
                    "qtd_guias",
                    "pasta_existe",
                ]
            )
            w.writerows(linhas)

    print()
    print("=" * 70)
    c = Counter(l[3] for l in linhas)
    for k in (
        "OK",
        "COPIA",
        "CORRIGIVEL",
        "SEM GUIA DO VALOR",
        "VALOR ERRADO",
        "SEM GUIA",
    ):
        if c.get(k):
            marcas = [l[0] for l in linhas if l[3] == k]
            extra = "" if k in ("OK", "COPIA") else " " + str(marcas)
            print("  %-20s %2d%s" % (k, c[k], extra))
    print()
    print("  CSV: %s" % CSV)
    print("  cache: %s (%d remessas)" % (CACHE, len(cache)))
    pendentes = [
        r["numero_remessa"] for r in remessas if r["numero_remessa"] not in cache
    ]
    if pendentes:
        print("  %d sem cache - rode de novo para continuar" % len(pendentes))

if __name__ == "__main__":
    main()
