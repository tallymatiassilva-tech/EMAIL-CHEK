"""Classifica grupos de comprovante compartilhado em duas dimensoes.

DUPLICACAO  - o valor do documento esta gravado em cada remessa?
              soma_banco vs valor do documento
FECHAMENTO  - o documento cobre exatamente a soma das guias?
              valor do documento vs soma das guias

As duas sao independentes. O reparar_agrupados.py so tratava
"duplicado E fecha". Grupo duplicado que nao fecha caia em
"a conferir" e continuava inflando o total.

Uso:
    python classificar_grupos.py
    python classificar_grupos.py --csv _grupos_classificados.csv

Somente leitura. Nada e gravado.
"""
import argparse
import csv
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02


def resolver(caminho, remessa):
    p = Path(str(caminho))
    candidatos = [p]
    if not p.is_absolute():
        candidatos.append(Path.cwd() / p)
    candidatos.append(Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name)
    for c in candidatos:
        if c.is_file():
            return c
    return None


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def valor_guia(reg):
    for chave in ("valor_reembolso_esperado", "valor_pago_jadlog", "valor_guia"):
        v = num(reg.get(chave))
        if v is not None:
            return v
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", dest="csv_saida")
    a = ap.parse_args()

    grupos = defaultdict(list)
    for reg in db.listar():
        caminho = reg.get("caminho_comp_cliente")
        if not caminho:
            continue
        arq = resolver(caminho, reg.get("numero_remessa"))
        if arq is None:
            continue
        try:
            h = hashlib.sha256(arq.read_bytes()).hexdigest()
        except OSError:
            continue
        grupos[h].append((reg.get("numero_remessa"), reg, arq))

    compartilhados = {h: v for h, v in grupos.items() if len(v) > 1}
    print("comprovantes distintos      :", len(grupos))
    print("compartilhados por 2+       :", len(compartilhados))
    print()

    linhas = []
    inflacao = 0.0
    fecham_dup = fecham_ok = nao_fecham = 0

    for h, itens in sorted(compartilhados.items(), key=lambda x: -len(x[1])):
        guias = [valor_guia(r) for _, r, _ in itens]
        lidos = {
            num(r.get("valor_reembolso_cliente"))
            for _, r, _ in itens
            if num(r.get("valor_reembolso_cliente")) is not None
        }

        soma_guias = round(sum(g for g in guias if g is not None), 2)
        soma_banco = round(sum(lidos) * len(itens), 2) if len(lidos) == 1 else None

        print("=" * 78)
        print("%s | %d remessas" % (itens[0][2].name[:52], len(itens)))

        if len(lidos) != 1:
            print("  valores lidos : %s" % (
                ", ".join("%.2f" % v for v in sorted(lidos)) or "nenhum"))
            print("  VEREDITO      : valores diferentes entre remessas - conferir manual")
            nao_fecham += 1
            print()
            continue

        doc = lidos.pop()
        print("  documento     : %.2f" % doc)
        print("  soma das guias: %.2f" % soma_guias)
        print("  soma no banco : %.2f" % sum(
            num(r.get("valor_reembolso_cliente")) or 0 for _, r, _ in itens))

        fecha = abs(doc - soma_guias) <= TOL
        duplicado = soma_banco is not None and soma_banco - doc > TOL

        if duplicado:
            excesso = round(soma_banco - doc, 2)
            inflacao += excesso
            print("  duplicacao    : SIM  (+%.2f no total)" % excesso)
        else:
            print("  duplicacao    : nao")

        print("  fecha com guia: %s" % ("sim" if fecha else
              "NAO (diferenca %.2f)" % abs(doc - soma_guias)))

        if duplicado and fecha:
            veredito = "duplicado e fecha -> reparo seguro"
            fecham_dup += 1
        elif duplicado and not fecha:
            veredito = "duplicado mas NAO fecha -> grupo incompleto?"
            nao_fecham += 1
        elif not duplicado and fecha:
            veredito = "ok"
            fecham_ok += 1
        else:
            veredito = "documento nao fecha com as guias"
            nao_fecham += 1

        print("  VEREDITO      :", veredito)
        print()
        for remessa, reg, _ in itens:
            print("    %-18s %-20s banco %10s | guia %s"
                  % (remessa, reg.get("status"),
                     reg.get("valor_reembolso_cliente"), valor_guia(reg)))
            linhas.append([
                remessa, itens[0][2].name, len(itens), reg.get("status"),
                reg.get("valor_reembolso_cliente"), valor_guia(reg), veredito,
            ])
        print()

    print("=" * 78)
    print("duplicado e fecha (reparo seguro) :", fecham_dup)
    print("duplicado sem fechar              :", nao_fecham)
    print("ok                                :", fecham_ok)
    print()
    print("total acima do real no banco      : %.2f" % inflacao)
    print("  (soma dos excessos por grupo, comparando com o valor do documento)")

    if a.csv_saida and linhas:
        with open(a.csv_saida, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([
                "remessa", "arquivo", "tamanho_grupo", "status",
                "valor_banco", "valor_guia", "veredito",
            ])
            w.writerows(linhas)
        print()
        print("planilha:", a.csv_saida)


if __name__ == "__main__":
    main()
