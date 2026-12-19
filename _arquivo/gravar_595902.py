"""Grava a guia correta da 18249200595902 (os R$ 11,97 do lote 1).

A pasta tem duas guias do mesmo cliente:
    JOSE RAILSON ARAUJO DO NASCIMENTO1.pdf   37.24  <- lida por engano
    KAUA LAYON DA SILVA GOMES1.pdf           25.27  <- o lote declara essa

USO
    python gravar_595902.py                      # mostra, nao grava
    python gravar_595902.py --aplicar            # grava
    python gravar_595902.py --aplicar --limpar-pago
"""

import argparse
import re
import shutil
from datetime import datetime
from pathlib import Path

import database as db

REM = "18249200595902"
LOTE = 1
TOL = 0.02
MOTIVO = (
    "Guia corrigida manualmente em 04/12/2026: pasta com duas guias do "
    "mesmo cliente (37,24 e 25,27). O lote declara 25,27; o pipeline "
    "leu 37,24. Diferenca de 11,97 na soma."
)


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def cols():
    with db.cursor() as cur:
        cur.execute("PRAGMA table_info(reembolsos)")
        return {r["name"] for r in cur.fetchall()}


def ler():
    import pdf_reader
    from config import PASTA_ANEXOS_PADRAO, TipoDoc
    from document_classifier import classificar

    pasta = Path(PASTA_ANEXOS_PADRAO) / REM
    guias, comps = [], []
    vg, vc = set(), set()
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            t, _ = classificar(arq)
        except Exception:
            continue
        try:
            if t == TipoDoc.GUIA:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA)
                v = d.get("valor_guia")
                if not v:
                    continue
                a = (
                    dig(d.get("cnpj")),
                    str(d.get("numero_guia") or ""),
                    round(float(v), 2),
                )
                if a in vg:
                    continue
                vg.add(a)
                guias.append({"arq": arq, "valor": round(float(v), 2)})
            elif t == TipoDoc.COMP_JADLOG:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_JADLOG)
                v = d.get("valor_pago_jadlog")
                if not v:
                    continue
                a = (round(float(v), 2), str(d.get("nosso_numero") or ""))
                if a in vc:
                    continue
                vc.add(a)
                comps.append({"arq": arq, "valor": round(float(v), 2)})
        except Exception:
            continue
    return guias, comps


def sums():
    with db.cursor() as cur:
        cur.execute(
            "SELECT SUM(l.valor_declarado) AS a, SUM(r.valor_guia) AS b, "
            "SUM(r.valor_pago_jadlog) AS c FROM lote_remessas l "
            "JOIN reembolsos r ON r.numero_remessa = l.numero_remessa "
            "WHERE l.lote_id = ?",
            (LOTE,),
        )
        return dict(cur.fetchone())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--limpar-pago", action="store_true")
    a = ap.parse_args()

    with db.cursor() as cur:
        cur.execute("SELECT * FROM reembolsos WHERE numero_remessa = ?", (REM,))
        r = cur.fetchone()
        if not r:
            raise SystemExit("remessa nao encontrada")
        r = dict(r)
        cur.execute(
            "SELECT valor_declarado FROM lote_remessas "
            "WHERE lote_id = ? AND numero_remessa = ?",
            (LOTE, REM),
        )
        d = cur.fetchone()
    if not d:
        raise SystemExit("sem valor declarado no lote")
    alvo = float(dict(d)["valor_declarado"])

    print("ANTES")
    print("  valor_guia       :", f(r.get("valor_guia")))
    print("  valor_pago_jadlog:", f(r.get("valor_pago_jadlog")))
    print("  declarado no lote:", f(alvo))

    guias, comps = ler()
    print("PASTA")
    for g in guias:
        print("  GUIA %-40s %8s" % (g["arq"].name[:40], f(g["valor"])))
    for c in comps:
        print("  COMP %-40s %8s" % (c["arq"].name[:40], f(c["valor"])))

    casam = [g for g in guias if abs(g["valor"] - alvo) <= TOL]
    if len(casam) != 1:
        raise SystemExit("ABORTADO: %d guia(s) com o valor declarado" % len(casam))
    guia = casam[0]
    comp = next((c for c in comps if abs(c["valor"] - alvo) <= TOL), None)

    print("\nALVO %.2f -> %s" % (alvo, guia["arq"].name))
    print(
        "COMP      ->", comp["arq"].name if comp else "nenhum com esse valor na pasta"
    )

    campos = {
        "valor_guia": guia["valor"],
        "caminho_guia": str(guia["arq"]),
        "motivo_incompleta": MOTIVO,
        "data_atualizacao": datetime.now().isoformat(timespec="seconds"),
    }
    if comp:
        campos["valor_pago_jadlog"] = comp["valor"]
        campos["caminho_comp_jadlog"] = str(comp["arq"])
    elif a.limpar_pago:
        campos["valor_pago_jadlog"] = None
        print("valor_pago_jadlog sera zerado")

    ok = cols()
    campos = {k: v for k, v in campos.items() if k in ok}

    if not a.aplicar:
        print("\nNADA GRAVADO. Rode com --aplicar")
        return

    for p in ("data/reembolsos.db", "reembolsos.db"):
        if Path(p).is_file():
            b = Path(p).with_name(
                "reembolsos_antes_%s.db" % datetime.now().strftime("%H%M%S")
            )
            shutil.copy2(p, b)
            print("backup:", b.name)
            break

    with db.cursor() as cur:
        cur.execute(
            "UPDATE reembolsos SET %s WHERE numero_remessa = ?"
            % ", ".join("%s = ?" % k for k in campos),
            list(campos.values()) + [REM],
        )

    s = sums()
    print("\nDEPOIS")
    print("  declarado : %.2f" % (s["a"] or 0))
    print("  guias     : %.2f" % (s["b"] or 0))
    print("  pagos     : %.2f" % (s["c"] or 0))
    print("  fecha?    :", abs(float(s["b"] or 0) - float(s["a"] or 0)) <= TOL)


if __name__ == "__main__":
    main()
