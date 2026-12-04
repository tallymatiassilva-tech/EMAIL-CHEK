"""Corrige pastas que contem documento de outra remessa. v1

DRY-RUN por padrao. Com --aplicar, MOVE arquivos para _revisao/ dentro
da propria pasta. NUNCA apaga nada.

POR QUE MOVER E NAO APAGAR
    O arquivo e o comprovante original que veio por e-mail. O que esta
    errado e o vinculo, nao o documento. A subpasta _revisao/ sai da
    leitura do pipeline (que so olha arquivos) e o original continua
    disponivel para conferencia.

CLASSIFICACAO DE CADA ARQUIVO
    GUIA_DESTA       valor bate com valor_guia do banco
    COMP_DESTA       nosso_numero casa com a guia desta remessa
    VALOR_DESTA      valor pago bate com valor_guia desta remessa
    DE_OUTRA         numero ou valor casa com a guia de OUTRA remessa
    INDEFINIDO       nao casa com nada

O QUE MOVE
    apenas DE_OUTRA. INDEFINIDO fica na pasta e aparece no relatorio,
    porque pode ser pagamento agrupado legitimo ou leitura ruim.

USO
    python corrigir_pastas.py                  # dry-run, lista o plano
    python corrigir_pastas.py --aplicar        # move
    python corrigir_pastas.py --aplicar --reprocessar
"""
import argparse
import shutil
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

SUBPASTA = "_revisao"
TOL = 0.01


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


def digitos(v):
    if not v:
        return ""
    return "".join(c for c in str(v) if c.isdigit())


def variantes(s):
    out = {s}
    if len(s) > 1:
        out.add(s[:-1])
    if len(s) > 2:
        out.add(s[:-2])
    sem = s.lstrip("0")
    if sem:
        out.add(sem)
        if len(sem) > 1:
            out.add(sem[:-1])
    return {x for x in out if len(x) >= 7}


def mesmo_titulo(a, b):
    da, dd = digitos(a), digitos(b)
    if not da or not dd:
        return False
    if da == dd:
        return True
    if variantes(da) & variantes(dd):
        return True
    menor, maior = (da, dd) if len(da) <= len(dd) else (dd, da)
    return len(menor) >= 7 and menor in maior


def brl(v):
    return "-" if v is None else ("%.2f" % v).replace(".", ",")


def carregar():
    with db.cursor() as c:
        c.execute("SELECT numero_remessa FROM lote_remessas")
        em_lote = {str(x["numero_remessa"]) for x in c.fetchall()}
        c.execute(
            "SELECT numero_remessa, status, tomador, valor_guia, numero_guia, "
            "valor_pago_jadlog, caminho_guia, caminho_comp_jadlog "
            "FROM reembolsos ORDER BY numero_remessa"
        )
        regs = [dict(x) for x in c.fetchall()]
    for r in regs:
        r["chave"] = str(r["numero_remessa"])
        r["guia_n"] = num(r.get("valor_guia"))
        r["pago_n"] = num(r.get("valor_pago_jadlog"))
        r["guia_tit"] = str(r.get("numero_guia") or "").strip()
        r["em_lote"] = r["chave"] in em_lote
    return regs


def ler(f):
    """Classifica e extrai um arquivo. Nunca levanta."""
    try:
        tipo, _ = classificar(f)
        dados = extrair_por_tipo(f, tipo)
    except Exception as e:
        return {"erro": "%s: %s" % (type(e).__name__, e), "tipo": "?"}
    return {
        "tipo": tipo,
        "numero_guia": dados.get("numero_guia"),
        "valor_guia": num(dados.get("valor_guia")),
        "nosso_numero": dados.get("nosso_numero"),
        "valor_pago": num(dados.get("valor_pago_jadlog")),
        "valor_reembolso": num(dados.get("valor_reembolso")),
        "erro": None,
    }


def classificar_arquivo(info, rem, base_por_chave):
    """Devolve (rotulo, chave_da_dona_ou_None, motivo)."""
    if info.get("erro"):
        return "INDEFINIDO", None, "erro de leitura: " + info["erro"][:50]

    tipo = info.get("tipo")
    if tipo == TipoDoc.GUIA:
        v = info.get("valor_guia")
        if v is not None and rem["guia_n"] is not None and abs(v - rem["guia_n"]) <= TOL:
            return "GUIA_DESTA", rem["chave"], "valor %.2f" % v
        if v is not None:
            for o in base_por_chave.values():
                if o["chave"] != rem["chave"] and o["guia_n"] is not None \
                        and abs(v - o["guia_n"]) <= TOL:
                    return "DE_OUTRA", o["chave"], "guia de %.2f existe em %s" % (v, o["chave"])
        return "INDEFINIDO", None, "guia de %.2f nao casa" % (v if v is not None else 0)

    if tipo == TipoDoc.COMP_JADLOG:
        nn = info.get("nosso_numero")
        if nn and rem.get("guia_tit") and mesmo_titulo(nn, rem["guia_tit"]):
            return "COMP_DESTA", rem["chave"], "numero do titulo casa"
        if nn:
            for o in base_por_chave.values():
                if o["chave"] != rem["chave"] and o["guia_tit"] \
                        and mesmo_titulo(nn, o["guia_tit"]):
                    return "DE_OUTRA", o["chave"], "titulo %s e da remessa %s" % (nn, o["chave"])
        v = info.get("valor_pago")
        if v is not None and rem["guia_n"] is not None and abs(v - rem["guia_n"]) <= TOL:
            return "VALOR_DESTA", rem["chave"], "valor %.2f casa com a guia" % v
        if v is not None:
            for o in base_por_chave.values():
                if o["chave"] != rem["chave"] and o["guia_n"] is not None \
                        and abs(v - o["guia_n"]) <= TOL:
                    return "DE_OUTRA", o["chave"], "valor %.2f e a guia de %s" % (v, o["chave"])
        return "INDEFINIDO", None, "valor %.2f maior que a guia, sem titulo" % (v or 0)

    if tipo == TipoDoc.COMP_CLIENTE:
        return "COMP_CLIENTE", rem["chave"], "comprovante do cliente"

    return "IGNORADO", None, "tipo %s" % tipo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--reprocessar", action="store_true")
    ap.add_argument("--remessas", default="")
    a = ap.parse_args()

    base = carregar()
    por_chave = {r["chave"]: r for r in base}

    if a.remessas:
        alvos = [x.strip() for x in a.remessas.split(",") if x.strip()]
    else:
        alvos = [r["chave"] for r in base
                 if r["guia_n"] is not None and r["pago_n"] is not None
                 and r["pago_n"] > r["guia_n"] + TOL]

    print("modo: %s" % ("APLICAR" if a.aplicar else "DRY-RUN"))
    print("remessas alvo: %d" % len(alvos))
    print("=" * 78)

    plano = []
    for chave in alvos:
        rem = por_chave.get(chave)
        if not rem:
            print("\n  %s  nao encontrada" % chave)
            continue
        if not rem.get("caminho_guia"):
            print("\n  %s  sem caminho_guia" % chave)
            continue
        pasta = Path(rem["caminho_guia"]).parent
        if not pasta.is_dir():
            print("\n  %s  pasta nao encontrada: %s" % (chave, pasta))
            continue

        print()
        print("  %s  %-24s guia %9s  pago %9s%s"
              % (chave, str(rem["status"])[:24],
                 brl(rem["guia_n"]), brl(rem["pago_n"]),
                 "  [lote]" if rem["em_lote"] else ""))
        print("  pasta: %s" % pasta.name)

        for f in sorted(pasta.iterdir()):
            if not f.is_file():
                continue
            if f.name.startswith(".") or f.name.startswith("~$"):
                continue
            info = ler(f)
            if info.get("tipo") == TipoDoc.PLANILHA:
                continue
            rotulo, dona, motivo = classificar_arquivo(info, rem, por_chave)
            marca = "  <-- MOVER" if rotulo == "DE_OUTRA" else ""
            print("     %-38s %-14s %s%s"
                  % (f.name[:38], rotulo, motivo[:44], marca))
            if rotulo == "DE_OUTRA":
                plano.append((f, pasta, chave, dona, motivo))

    print()
    print("=" * 78)
    print("arquivos a mover: %d" % len(plano))
    for f, pasta, origem, dona, motivo in plano:
        print("  %s/%s  ->  _revisao/   (%s)" % (origem, f.name, motivo))
    print("=" * 78)

    if not plano:
        print("\nnada a mover.")
        return

    if not a.aplicar:
        print("\nDRY-RUN. Nada foi movido. Use --aplicar")
        return

    movidos = []
    for f, pasta, origem, dona, motivo in plano:
        destino = pasta / SUBPASTA
        destino.mkdir(exist_ok=True)
        alvo = destino / f.name
        if alvo.exists():
            alvo = destino / ("%s_dup_%s" % (f.stem, f.suffix.lstrip(".")))
            n = 1
            while alvo.exists():
                alvo = destino / ("%s_dup%d.%s" % (f.stem, n, f.suffix.lstrip(".")))
                n += 1
        try:
            shutil.move(str(f), str(alvo))
            movidos.append((origem, f.name))
            print("  movido: %s/%s -> %s" % (origem, f.name, alvo.name))
        except OSError as e:
            print("  FALHOU %s/%s: %s" % (origem, f.name, e))

    print()
    print("movidos: %d" % len(movidos))

    if a.reprocessar:
        from pipeline import processar_remessa
        afetadas = sorted({m[0] for m in movidos})
        print()
        print("reprocessando %d remessa(s)..." % len(afetadas))
        for chave in afetadas:
            rem = por_chave.get(chave)
            if not rem or not rem.get("caminho_guia"):
                continue
            pasta = Path(rem["caminho_guia"]).parent
            try:
                r = processar_remessa(pasta, chave)
                depois = db.buscar_por_remessa(chave)
                print("  %s -> %s  guia %s  pago %s"
                      % (chave, (depois or {}).get("status"),
                         brl(num((depois or {}).get("valor_guia"))),
                         brl(num((depois or {}).get("valor_pago_jadlog")))))
            except Exception as e:
                print("  %s ERRO: %s" % (chave, e))
    else:
        print()
        print("os caminhos no banco agora apontam para arquivos movidos.")
        print("rode de novo com --reprocessar para regravar as remessas.")


if __name__ == "__main__":
    main()
