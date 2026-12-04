"""Corrige pastas com documento de outra remessa. v2

NAO le PDF: trabalha sobre conferencia_vinculo.csv, que voce ja conferiu.
Sem OCR, roda em segundos e reproduz o que esta no relatorio.

PREREQUISITO, nesta ordem
    python corrigir_valor_banco.py            # dry-run
    python corrigir_valor_banco.py --aplicar  # limpa valor_guia com texto
    python relatorio_conferencia.py           # regera o csv com valor limpo
    python corrigir_pastas_v2.py              # dry-run deste

REGRA DE MOVIMENTO
    Move para <pasta>/_revisao/ apenas o arquivo cujo valor prova que ele
    pertence a OUTRA remessa. A prova e uma destas:
      - o valor e a guia de outra remessa no banco
      - na mesma pasta existe guia e comprovante com o mesmo valor
        (conjunto completo de outra remessa)
    A subpasta sai da leitura do pipeline. Nada e apagado.

NAO MOVE
    - comprovante do cliente
    - comprovante sem par identificado (pode ser agrupamento legitimo)
    - nada quando a guia da remessa e menor que --min-guia (guia mal lida)

USO
    python corrigir_pastas_v2.py
    python corrigir_pastas_v2.py --aplicar
    python corrigir_pastas_v2.py --aplicar --reprocessar
"""
import argparse
import csv
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CSV_REL = Path("conferencia_vinculo.csv")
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


def brl(v):
    return "-" if v is None else ("%.2f" % v).replace(".", ",")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--reprocessar", action="store_true")
    ap.add_argument("--min-guia", type=float, default=1.00)
    ap.add_argument("--csv", default=str(CSV_REL))
    a = ap.parse_args()

    csv_path = Path(a.csv)
    if not csv_path.is_file():
        raise SystemExit(
            "csv nao encontrado: %s\nrode antes: python relatorio_conferencia.py"
            % csv_path.name
        )

    with db.cursor() as c:
        c.execute(
            "SELECT numero_remessa, valor_guia, caminho_guia, status "
            "FROM reembolsos"
        )
        base = {str(r["numero_remessa"]): dict(r) for r in c.fetchall()}

    indice = defaultdict(list)
    for chave, reg in base.items():
        v = num(reg.get("valor_guia"))
        if v is not None:
            indice[v].append(chave)

    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        linhas = list(csv.DictReader(fh, delimiter=";"))

    por_rem = defaultdict(list)
    for linha in linhas:
        por_rem[str(linha.get("remessa") or "").strip()].append(linha)

    print("modo: %s" % ("APLICAR" if a.aplicar else "DRY-RUN"))
    print("csv : %s (%d linha(s))" % (csv_path.name, len(linhas)))
    print("=" * 78)

    plano = []
    manuais = []

    for chave in sorted(por_rem):
        reg = base.get(chave)
        if not reg:
            print("\n  %s  nao esta no banco" % chave)
            continue
        if not reg.get("caminho_guia"):
            print("\n  %s  sem caminho_guia no banco" % chave)
            continue
        pasta = Path(reg["caminho_guia"]).parent
        if not pasta.is_dir():
            print("\n  %s  pasta nao encontrada: %s" % (chave, pasta))
            continue

        desta = num(reg.get("valor_guia"))

        print("\n  %s   %s" % (chave, str(reg.get("status") or "")[:24]))
        print("     pasta: %s" % pasta.name)

        if desta is None:
            print("     SKIP: valor_guia vazio ou com texto no banco")
            print("           rode corrigir_valor_banco.py e regere o csv")
            continue
        if desta < a.min_guia:
            print("     SKIP: guia de R$ %s e leitura ruim" % brl(desta))
            print("           o problema e valor, nao vinculo")
            continue

        print("     guia desta remessa: R$ %s" % brl(desta))

        guias = defaultdict(list)
        comps = defaultdict(list)
        for linha in por_rem[chave]:
            tipo = str(linha.get("tipo") or "").strip()
            nome = str(linha.get("arquivo") or "").strip()
            v = num(linha.get("valor"))
            if not nome or v is None:
                continue
            if tipo == "GUIA":
                guias[v].append(nome)
            elif tipo == "COMP_JADLOG":
                comps[v].append(nome)

        estrangeiros = sorted(
            v for v in set(list(guias) + list(comps))
            if abs(v - desta) > TOL
        )

        for v in estrangeiros:
            nomes = guias.get(v, []) + comps.get(v, [])
            donas = [x for x in indice.get(v, []) if x != chave]
            provas = []
            if donas:
                provas.append("guia de %s" % donas[0])
            if v in guias and v in comps:
                provas.append("guia e comprovante do mesmo valor na pasta")

            if provas:
                for nome in nomes:
                    plano.append((pasta, nome, chave, v, provas[0]))
                    print("     MOVER  %-40s R$ %-10s %s"
                          % (nome[:40], brl(v), provas[0]))
            else:
                for nome in nomes:
                    manuais.append((chave, nome, v))
                    print("     MANTER %-40s R$ %-10s sem par identificado"
                          % (nome[:40], brl(v)))

    print()
    print("=" * 78)
    print("arquivos a mover: %d" % len(plano))
    for pasta, nome, origem, v, prova in plano:
        print("  %s/%s  ->  _revisao/   (R$ %s; %s)"
              % (pasta.name, nome, brl(v), prova))

    if manuais:
        print()
        print("mantidos para decisao manual: %d" % len(manuais))
        for chave, nome, v in manuais:
            print("  %s  %-40s R$ %s" % (chave, nome[:40], brl(v)))

    print("=" * 78)

    if not plano:
        print("\nnada a mover.")
        return

    if not a.aplicar:
        print("\nDRY-RUN. Nada foi movido. Use --aplicar")
        return

    movidos = []
    for pasta, nome, origem, v, prova in plano:
        origem_p = pasta / nome
        if not origem_p.is_file():
            print("  pulado, nao existe: %s/%s" % (pasta.name, nome))
            continue
        destino_dir = pasta / SUBPASTA
        destino_dir.mkdir(exist_ok=True)
        alvo = destino_dir / nome
        if alvo.exists():
            n = 1
            while alvo.exists():
                alvo = destino_dir / ("%s_dup%d%s" % (alvo.stem, n, alvo.suffix))
                n += 1
        try:
            shutil.move(str(origem_p), str(alvo))
            movidos.append((origem, nome))
            print("  movido: %s/%s -> _revisao/%s"
                  % (pasta.name, nome, alvo.name))
        except OSError as e:
            print("  FALHOU %s/%s: %s" % (pasta.name, nome, e))

    print()
    print("movidos: %d" % len(movidos))

    if not a.reprocessar:
        print()
        print("os caminhos no banco podem apontar para arquivos movidos.")
        print("rode de novo com --reprocessar para regravar as remessas.")
        return

    from pipeline import processar_remessa

    afetadas = sorted({m[0] for m in movidos})
    print()
    print("reprocessando %d remessa(s)..." % len(afetadas))
    for chave in afetadas:
        reg = base.get(chave)
        if not reg or not reg.get("caminho_guia"):
            continue
        pasta = Path(reg["caminho_guia"]).parent
        try:
            processar_remessa(pasta, chave)
        except Exception as e:
            print("  %s ERRO: %s: %s" % (chave, type(e).__name__, e))
            continue
        novo = db.buscar_por_remessa(chave) or {}
        nome_comp = ""
        if novo.get("caminho_comp_jadlog"):
            nome_comp = Path(novo["caminho_comp_jadlog"]).name
        print("  %s -> %-22s guia %-10s pago %-10s %s"
              % (chave, str(novo.get("status"))[:22],
                 brl(num(novo.get("valor_guia"))),
                 brl(num(novo.get("valor_pago_jadlog"))),
                 nome_comp or "(sem comprovante)"))


if __name__ == "__main__":
    main()
