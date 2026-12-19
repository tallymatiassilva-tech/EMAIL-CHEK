"""Onde estao os R$ 11,97: declarado x guia nas 30 remessas do lote 1.

O QUE A CONFERENCIA ANTERIOR MOSTROU
    soma valor_declarado (planilha) : 760.02   <- bate o comprovante
    soma valor_guia (banco)         : 771.99
    diferenca                       :  11.97

    O lote esta sem duplicatas e sem remessas ausentes, entao a diferenca
    vem de pelo menos uma remessa cujo valor_guia no banco difere do valor
    declarado na planilha. Este script localiza quais.

TRES FONTES COMPARADAS, POR REMESSA
    1. junto.xlsx          valor declarado pelo cliente
    2. lote_remessas       o que ficou gravado quando o lote foi criado
    3. reembolsos          valor_guia lido dos documentos

    Se 1 e 2 divergirem, o lote foi gravado errado.
    Se 2 e 3 divergirem, a guia nao corresponde a linha da planilha.

DEPOIS, SO NAS DIVERGENTES
    Abre a pasta e lista as guias que existem la, com valor, CNPJ e
    numero_guia. E o que mostra se a guia lida e de outra remessa.

Somente leitura.
"""
import argparse
import hashlib
import re
from pathlib import Path

import database as db

LOTE = 1
TOL = 0.02
CSV_SAIDA = Path("divergencia_lote1.csv")


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def planilha_do_lote():
    try:
        from config import PASTA_ANEXOS_PADRAO
    except Exception:
        return None
    try:
        pastas = [p for p in Path(PASTA_ANEXOS_PADRAO).iterdir() if p.is_dir()]
    except OSError:
        return None
    for pasta in pastas:
        try:
            for f in pasta.iterdir():
                if f.is_file() and f.name.lower().startswith("junto"):
                    return f
        except OSError:
            continue
    return None


def ler_planilha(arq):
    """REMESSA -> valor declarado, direto do xlsx."""
    if not arq:
        return {}
    try:
        import openpyxl
    except ImportError:
        print("  openpyxl ausente - pulando leitura do xlsx")
        return {}
    try:
        wb = openpyxl.load_workbook(arq, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        dados = list(ws.iter_rows(values_only=True))
        wb.close()
    except Exception as e:
        print("  nao consegui ler %s: %s" % (arq.name, e))
        return {}

    if not dados:
        return {}
    cab = [str(c or "").strip().upper() for c in dados[0]]
    if "REMESSA" not in cab or "VALOR" not in cab:
        print("  cabecalho inesperado:", cab)
        return {}
    i_r, i_v = cab.index("REMESSA"), cab.index("VALOR")

    mapa = {}
    for linha in dados[1:]:
        if len(linha) <= max(i_r, i_v):
            continue
        rem = str(linha[i_r] or "").strip()
        if not (rem.isdigit() and len(rem) == 14):
            continue
        val = linha[i_v]
        try:
            mapa[rem] = float(val)
        except (TypeError, ValueError):
            continue
    return mapa


def guias_da_pasta(numero):
    """Guias distintas na pasta de uma remessa."""
    try:
        from config import PASTA_ANEXOS_PADRAO
        from document_classifier import classificar
        from config import TipoDoc
        import pdf_reader
    except Exception as e:
        print("     modulos de leitura indisponiveis:", e)
        return []

    pasta = Path(PASTA_ANEXOS_PADRAO) / numero
    if not pasta.is_dir():
        return []

    vistos, achados = set(), []
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            h = hashlib.sha256(arq.read_bytes()).hexdigest()
        except OSError:
            continue
        if h in vistos:
            continue
        vistos.add(h)
        try:
            if classificar(arq)[0] != TipoDoc.GUIA:
                continue
            d = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA)
        except Exception:
            continue
        if not d.get("valor_guia"):
            continue
        achados.append({
            "arquivo": arq.name,
            "valor": float(d["valor_guia"]),
            "cnpj": dig(d.get("cnpj")),
            "numero_guia": d.get("numero_guia"),
            "confianca": d.get("confianca") or 0,
        })
    return achados


def principal(inspecionar):
    with db.cursor() as cur:
        cur.execute("SELECT * FROM lotes WHERE id = ?", (LOTE,))
        linha = cur.fetchone()
        if not linha:
            raise SystemExit("lote %d nao existe" % LOTE)
        lote = dict(linha)
        cur.execute(
            "SELECT numero_remessa, valor_declarado, grupo "
            "FROM lote_remessas WHERE lote_id = ? ORDER BY numero_remessa",
            (LOTE,))
        vinc = [dict(r) for r in cur.fetchall()]

    xlsx = ler_planilha(planilha_do_lote())

    print("=" * 92)
    print("1. LOTE %d: PLANILHA x LOTE x BANCO" % LOTE)
    print("=" * 92)
    print("  %-16s %10s %10s %10s %10s  %-22s"
          % ("remessa", "planilha", "lote", "guia", "dif", "status"))

    registros = []
    with db.cursor() as cur:
        for v in vinc:
            rem = v["numero_remessa"]
            cur.execute(
                "SELECT status, valor_guia, valor_pago_jadlog, cnpj_guia, "
                "cnpj_cliente, cliente FROM reembolsos WHERE numero_remessa = ?",
                (rem,))
            r = cur.fetchone() or {}
            r = dict(r)
            vx = xlsx.get(rem)
            vl = v.get("valor_declarado")
            vg = r.get("valor_guia")
            dif = (float(vg) - float(vl)) if (vg is not None and vl is not None) else None

            registros.append({
                "remessa": rem,
                "planilha": vx,
                "lote": float(vl) if vl is not None else None,
                "guia": float(vg) if vg is not None else None,
                "pago": r.get("valor_pago_jadlog"),
                "dif": dif,
                "grupo": v.get("grupo"),
                "status": r.get("status"),
                "cnpj_guia": dig(r.get("cnpj_guia")),
                "cnpj_cliente": dig(r.get("cnpj_cliente")),
                "cliente": r.get("cliente") or "",
            })

    for reg in registros:
        marca = "" if (reg["dif"] is None or abs(reg["dif"]) <= TOL) else "  <<<"
        print("  %-16s %10s %10s %10s %10s  %-22s%s"
              % (reg["remessa"], f(reg["planilha"]), f(reg["lote"]),
                 f(reg["guia"]), f(reg["dif"]), (reg["status"] or "")[:22], marca))

    print()
    print("=" * 92)
    print("2. FECHAMENTO")
    print("=" * 92)
    soma_lote = round(sum(r["lote"] or 0 for r in registros), 2)
    soma_guia = round(sum(r["guia"] or 0 for r in registros), 2)
    print("  soma do lote (valor_declarado) : %.2f" % soma_lote)
    print("  soma das guias no banco        : %.2f" % soma_guia)
    print("  diferenca                      : %.2f" % round(soma_guia - soma_lote, 2))
    if xlsx:
        soma_xlsx = round(sum(v for k, v in xlsx.items()
                              if k in {r["remessa"] for r in registros}), 2)
        print("  soma da planilha relida        : %.2f" % soma_xlsx)
        print("  planilha == lote?              :",
              abs(soma_xlsx - soma_lote) <= TOL)

    divergentes = [r for r in registros
                   if r["dif"] is not None and abs(r["dif"]) > TOL]
    print()
    print("  remessas com guia != declarado :", len(divergentes))
    if divergentes:
        positivas = round(sum(r["dif"] for r in divergentes if r["dif"] > 0), 2)
        negativas = round(sum(r["dif"] for r in divergentes if r["dif"] < 0), 2)
        print("    soma das diferencas positivas: %+.2f" % positivas)
        print("    soma das diferencas negativas: %+.2f" % negativas)
        print("    efeito liquido                : %+.2f"
              % round(positivas + negativas, 2))

    # planilha vs lote, se o xlsx foi lido
    if xlsx:
        plano = [r for r in registros
                 if r["planilha"] is not None and r["lote"] is not None
                 and abs(r["planilha"] - r["lote"]) > TOL]
        print()
        print("  planilha != lote gravado       :", len(plano))
        for r in plano:
            print("     %s planilha %.2f | lote %.2f"
                  % (r["remessa"], r["planilha"], r["lote"]))

    # CNPJ da guia x CNPJ do cliente nas divergentes
    trocadas = [r for r in divergentes
                if r["cnpj_guia"] and r["cnpj_cliente"]
                and r["cnpj_guia"] != r["cnpj_cliente"]]
    print()
    print("  divergentes com cnpj da guia != cnpj do cliente:", len(trocadas))
    for r in trocadas:
        print("     %s guia %s | cliente %s"
              % (r["remessa"], r["cnpj_guia"], r["cnpj_cliente"]))

    # CSV
    with CSV_SAIDA.open("w", newline="", encoding="utf-8-sig") as fh:
        import csv
        w = csv.writer(fh, delimiter=";")
        w.writerow(["remessa", "grupo", "planilha", "lote", "guia", "pago",
                    "diferenca_guia_lote", "status", "cnpj_guia",
                    "cnpj_cliente", "cliente"])
        for r in registros:
            w.writerow([
                r["remessa"], r["grupo"], f(r["planilha"]), f(r["lote"]),
                f(r["guia"]), f(r["pago"]), f(r["dif"]), r["status"],
                r["cnpj_guia"], r["cnpj_cliente"], r["cliente"],
            ])
    print()
    print("CSV: %s (%d linha(s))" % (CSV_SAIDA, len(registros)))

    if not inspecionar or not divergentes:
        print()
        print("  Use --pastas para abrir as pastas das divergentes.")
        return

    print()
    print("=" * 92)
    print("3. GUIAS NAS PASTAS DAS DIVERGENTES")
    print("=" * 92)
    for r in divergentes:
        print()
        print("  %s  %s" % (r["remessa"], r["cliente"][:44]))
        print("     declarado %s | guia no banco %s | dif %+.2f"
              % (f(r["lote"]), f(r["guia"]), r["dif"] or 0))
        guias = guias_da_pasta(r["remessa"])
        if not guias:
            print("     nenhuma guia legivel na pasta")
            continue
        print("     %d guia(s) distinta(s):" % len(guias))
        for g in guias:
            casa = (r["lote"] is not None
                    and abs(g["valor"] - r["lote"]) <= TOL)
            print("        %-42s %8s  cnpj %s  %s"
                  % (g["arquivo"][:42], f(g["valor"]),
                     g["cnpj"] or "-",
                     "<- bate o declarado" if casa else ""))
        valores = {round(g["valor"], 2) for g in guias}
        if r["guia"] is not None and round(r["guia"], 2) not in valores:
            print("        ATENCAO: a guia gravada no banco (%.2f) nao esta"
                  % r["guia"])
            print("        entre as guias da pasta - o caminho aponta para outro lugar")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pastas", action="store_true",
                    help="abre as pastas das remessas divergentes")
    a = ap.parse_args()
    principal(a.pastas)
