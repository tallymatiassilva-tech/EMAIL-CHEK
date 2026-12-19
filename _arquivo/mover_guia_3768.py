"""Resolve a guia de 37,24 guardada na pasta da 18249200595902.

A 18249200606204 ja tem guia e comprovante proprios (37,24). Entao o
arquivo na pasta errada tende a ser copia - a acao correta e --quarentena.

USO
    python mover_guia_3768.py
    python mover_guia_3768.py --quarentena
    python mover_guia_3768.py --mover
"""

import argparse
import hashlib
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path

logging.disable(logging.CRITICAL)

import database as db

ORIGEM = "18249200595902"
DESTINO = "18249200606204"
LOTE = 1
TOL = 0.02
QUAR = Path("_quarentena")


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def ler(rem):
    import pdf_reader
    from config import PASTA_ANEXOS_PADRAO, TipoDoc
    from document_classifier import classificar

    pasta = Path(PASTA_ANEXOS_PADRAO) / rem
    if not pasta.is_dir():
        raise SystemExit("pasta ausente: %s" % pasta)
    out = []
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
        out.append(
            {
                "arq": arq,
                "valor": round(float(v), 2),
                "num": dig(d.get("numero_guia")),
                "cnpj": dig(d.get("cnpj")),
                "hash": hashlib.sha256(arq.read_bytes()).hexdigest(),
            }
        )
    return out, pasta


def declarado(rem):
    with db.cursor() as cur:
        cur.execute(
            "SELECT valor_declarado FROM lote_remessas "
            "WHERE lote_id = ? AND numero_remessa = ?",
            (LOTE, rem),
        )
        r = cur.fetchone()
    if not r:
        raise SystemExit("sem valor declarado para %s" % rem)
    return float(dict(r)["valor_declarado"])


def refs(caminho):
    p = str(caminho)
    with db.cursor() as cur:
        cur.execute(
            "SELECT numero_remessa FROM reembolsos WHERE caminho_guia = ? "
            "UNION SELECT numero_remessa FROM reembolsos "
            "WHERE caminho_comp_jadlog = ?",
            (p, p),
        )
        return [r["numero_remessa"] for r in cur.fetchall()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quarentena", action="store_true")
    ap.add_argument("--mover", action="store_true")
    a = ap.parse_args()

    do = declarado(ORIGEM)
    dd = declarado(DESTINO)
    go, pasta_o = ler(ORIGEM)
    gd, pasta_d = ler(DESTINO)

    print("ORIGEM  %s  declara %s" % (ORIGEM, f(do)))
    for g in go:
        print(
            "   %-42s %8s  num %s"
            % (g["arq"].name[:42], f(g["valor"]), g["num"] or "-")
        )
    print("DESTINO %s  declara %s" % (DESTINO, f(dd)))
    for g in gd:
        print(
            "   %-42s %8s  num %s"
            % (g["arq"].name[:42], f(g["valor"]), g["num"] or "-")
        )

    sobras = [g for g in go if abs(g["valor"] - do) > TOL]
    print()
    if not sobras:
        print("Nada a fazer: a origem so tem guia do valor declarado.")
        return

    plano = []
    for s in sobras:
        estado = "AUSENTE"
        par = None
        for g in gd:
            if s["num"] and g["num"] == s["num"]:
                estado, par = "COPIA", g
                break
        if not par:
            for g in gd:
                if g["hash"] == s["hash"]:
                    estado, par = "COPIA", g
                    break
        if not par:
            for g in gd:
                if abs(g["valor"] - s["valor"]) <= TOL:
                    estado, par = "CONFLITO", g
                    break

        usados = refs(s["arq"])
        print("SOBRA  %s (%.2f) num %s" % (s["arq"].name, s["valor"], s["num"] or "-"))
        print("   veredito      :", estado)
        if par:
            print(
                "   par no destino: %s (num %s)" % (par["arq"].name, par["num"] or "-")
            )
        print("   citado no banco:", usados or "nenhum registro")
        plano.append((s, estado, usados))

    print()
    print("=" * 70)
    if not (a.quarentena or a.mover):
        print("NADA FOI ALTERADO.")
        print("  --quarentena  se veredito = COPIA")
        print("  --mover       se veredito = AUSENTE")
        return

    for s, estado, usados in plano:
        if usados:
            print("pulado (banco aponta para o arquivo):", s["arq"].name)
            continue
        if a.quarentena:
            if estado != "COPIA":
                print("pulado (nao e copia):", s["arq"].name)
                continue
            d = QUAR / ORIGEM
            d.mkdir(parents=True, exist_ok=True)
            alvo = d / ("%s__%s" % (datetime.now().strftime("%H%M%S"), s["arq"].name))
            shutil.move(str(s["arq"]), str(alvo))
            print("quarentena:", alvo)
        elif a.mover:
            if estado != "AUSENTE":
                print("pulado (destino ja tem):", s["arq"].name)
                continue
            alvo = pasta_d / s["arq"].name
            if alvo.exists():
                alvo = pasta_d / (
                    "%s__%s" % (datetime.now().strftime("%H%M%S"), s["arq"].name)
                )
            shutil.move(str(s["arq"]), str(alvo))
            print("movido:", alvo)

    print()
    print("Depois rode: python ver_ambiguas_leve.py --refazer")


if __name__ == "__main__":
    main()
