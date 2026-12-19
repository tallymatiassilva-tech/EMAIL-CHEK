"""Relatorio de conferencia das pastas com comprovante trocado. v1

LE SOMENTE. Nao move, nao apaga, nao grava no banco.
Gera conferencia_vinculo.csv para decisao manual.

POR QUE MANUAL
    O teste de nosso_numero mostrou que o numero do boleto NAO e o numero
    da guia (0 de 7 achados no texto da guia). Sem identificador
    confiavel, mover arquivo automaticamente por valor e arriscado.

USO
    python relatorio_conferencia.py
"""
import csv
import sys
from pathlib import Path

import database as db
from config import TipoDoc
from document_classifier import classificar
from pdf_reader import extrair_por_tipo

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

SAIDA = Path("conferencia_vinculo.csv")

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
    return "" if v is None else ("%.2f" % v).replace(".", ",")


def ler(f):
    try:
        tipo, _ = classificar(f)
        dados = extrair_por_tipo(f, tipo)
    except Exception as e:
        return {"tipo": "ERRO", "erro": str(e)[:60]}
    return {
        "tipo": tipo,
        "valor_guia": num(dados.get("valor_guia")),
        "valor_pago": num(dados.get("valor_pago_jadlog")),
        "numero_guia": dados.get("numero_guia"),
        "nosso_numero": dados.get("nosso_numero"),
    }


def main():
    with db.cursor() as c:
        c.execute("SELECT numero_remessa FROM lote_remessas")
        em_lote = {str(x["numero_remessa"]) for x in c.fetchall()}
        c.execute(
            "SELECT numero_remessa, status, tomador, valor_guia, "
            "valor_pago_jadlog, caminho_guia, caminho_comp_jadlog "
            "FROM reembolsos WHERE numero_remessa IN (%s)"
            % ",".join("?" * len(CASOS)),
            tuple(CASOS),
        )
        regs = {str(r["numero_remessa"]): dict(r) for r in c.fetchall()}

    linhas = []
    for chave in CASOS:
        r = regs.get(chave)
        if not r:
            continue
        if not r.get("caminho_guia"):
            continue
        pasta = Path(r["caminho_guia"]).parent
        if not pasta.is_dir():
            continue

        guia_valor = num(r.get("valor_guia"))
        guia_arq = Path(r["caminho_guia"]).name
        comp_gravado = (
            Path(r["caminho_comp_jadlog"]).name
            if r.get("caminho_comp_jadlog") else "(nenhum)"
        )

        print()
        print("=" * 78)
        print("%s  %s" % (chave, (r.get("tomador") or "")[:44]))
        print("  status %s%s" % (r.get("status"),
                                "  [em lote]" if chave in em_lote else ""))
        print("  guia   %s  R$ %s" % (guia_arq, brl(guia_valor)))
        print("  gravado como comprovante: %s" % comp_gravado)
        print("-" * 78)

        for f in sorted(pasta.iterdir()):
            if not f.is_file() or f.name.startswith("."):
                continue
            info = ler(f)
            if info.get("tipo") == TipoDoc.PLANILHA:
                continue
            tipo = info.get("tipo")
            if tipo == TipoDoc.GUIA:
                v = info.get("valor_guia")
                marca = "GUIA DESTA" if (
                    v is not None and guia_valor is not None
                    and abs(v - guia_valor) <= 0.01) else "guia de outro valor"
                print("  GUIA        %-40s R$ %-10s %s"
                      % (f.name[:40], brl(v), marca))
                linhas.append([chave, "GUIA", f.name, brl(v), marca, "", ""])
            elif tipo == TipoDoc.COMP_JADLOG:
                v = info.get("valor_pago")
                marca = "bate com a guia" if (
                    v is not None and guia_valor is not None
                    and abs(v - guia_valor) <= 0.01) else "nao bate"
                print("  COMP JADLOG %-40s R$ %-10s %s"
                      % (f.name[:40], brl(v), marca))
                linhas.append([chave, "COMP_JADLOG", f.name, brl(v), marca,
                               info.get("nosso_numero") or "",
                               "SIM" if f.name == comp_gravado else ""])
            elif tipo == TipoDoc.COMP_CLIENTE:
                v = info.get("valor_reembolso")
                print("  COMP CLIENTE %-39s R$ %-10s"
                      % (f.name[:39], brl(v)))
                linhas.append([chave, "COMP_CLIENTE", f.name, brl(v), "", "", ""])

    with open(SAIDA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([
            "remessa", "tipo", "arquivo", "valor", "conferencia",
            "nosso_numero", "gravado_como_comprovante",
        ])
        w.writerows(linhas)

    print()
    print("=" * 78)
    print("csv gerado: %s (%d linha(s))" % (SAIDA.name, len(linhas)))
    print("nada foi movido nem apagado.")


if __name__ == "__main__":
    main()
