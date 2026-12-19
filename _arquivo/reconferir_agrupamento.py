"""Reconfere agrupamento usando a coluna caminho_comp_cliente.

O reparar_agrupados.py procurou o padrao comprovante_cliente_* na pasta
e enxergou 22 arquivos. O banco aponta 163. Este script usa a coluna do
banco como fonte, entao cobre os 163.

Uso:
    python reconferir_agrupamento.py
    python reconferir_agrupamento.py --csv _grupos.csv

Somente leitura.
"""
import argparse
import csv
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02
SAIDA = Path("_grupos.csv")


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

    registros = db.listar()
    com_caminho = [r for r in registros if r.get("caminho_comp_cliente")]

    grupos = defaultdict(list)
    sem_arquivo = []
    ilegiveis = []

    for reg in com_caminho:
        remessa = reg.get("numero_remessa")
        arq = resolver(reg["caminho_comp_cliente"], remessa)
        if arq is None:
            sem_arquivo.append(remessa)
            continue
        try:
            h = hashlib.sha256(arq.read_bytes()).hexdigest()
        except OSError as e:
            ilegiveis.append((remessa, str(e)[:40]))
            continue
        grupos[h].append((remessa, reg, arq))

    print("remessas no banco            :", len(registros))
    print("com caminho_comp_cliente     :", len(com_caminho))
    print("arquivo localizado           :", sum(len(v) for v in grupos.values()))
    print("arquivo NAO localizado       :", len(sem_arquivo))
    print("arquivo ilegivel             :", len(ilegiveis))
    print("comprovantes distintos       :", len(grupos))

    if sem_arquivo:
        print()
        print("sem arquivo:", ", ".join(str(x) for x in sem_arquivo[:10]))

    repetidos = {h: v for h, v in grupos.items() if len(v) > 1}
    print("compartilhados por 2+ remessas:", len(repetidos))
    print()

    if not repetidos:
        print("nenhum comprovante compartilhado. Nada a reparar.")
        return

    linhas = []
    inflados = 0
    distrib = 0
    duvidosos = 0

    for h, itens in sorted(repetidos.items(), key=lambda x: -len(x[1])):
        soma_guias = 0.0
        guias_ok = True
        valores = set()
        for remessa, reg, arq in itens:
            g = valor_guia(reg)
            if g is None:
                guias_ok = False
            else:
                soma_guias += g
            v = num(reg.get("valor_reembolso_cliente"))
            if v is not None:
                valores.add(v)
            linhas.append([
                remessa, itens[0][2].name, len(itens),
                reg.get("status"), v, g,
            ])

        soma_guias = round(soma_guias, 2)
        soma_cliente = round(
            sum(num(r.get("valor_reembolso_cliente")) or 0 for _, r, _ in itens), 2
        )

        if not guias_ok:
            veredito = "SEM VALOR DE GUIA"
            duvidosos += 1
        elif len(valores) == 1:
            doc = next(iter(valores))
            if abs(soma_guias - doc) <= TOL:
                if abs(soma_cliente - soma_guias) <= TOL:
                    veredito = "JA DISTRIBUIDO"
                    distrib += 1
                else:
                    veredito = "INFLADO: distribuir %.2f" % soma_guias
                    inflados += 1
            else:
                veredito = "DOC %.2f != GUIAS %.2f" % (doc, soma_guias)
                duvidosos += 1
        elif abs(soma_cliente - soma_guias) <= TOL:
            veredito = "JA DISTRIBUIDO"
            distrib += 1
        else:
            veredito = "VARIOS VALORES: conferir"
            duvidosos += 1

        print("=" * 78)
        print("%s | %d remessas" % (itens[0][2].name[:56], len(itens)))
        print("  soma das guias   : %.2f" % soma_guias)
        print("  soma no banco    : %.2f" % soma_cliente)
        print("  valores distintos: %s"
              % (", ".join("%.2f" % v for v in sorted(valores)) or "nenhum"))
        print("  VEREDITO         :", veredito)
        print()
        for remessa, reg, _ in itens:
            print("    %-18s %-20s %10s | guia %s"
                  % (remessa, reg.get("status"),
                     reg.get("valor_reembolso_cliente"),
                     valor_guia(reg)))
        print()

    print("=" * 78)
    print("INFLADOS (precisam de reparo):", inflados)
    print("ja distribuidos              :", distrib)
    print("a conferir                   :", duvidosos)

    if a.csv_saida and linhas:
        with open(a.csv_saida, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([
                "remessa", "arquivo", "tamanho_grupo",
                "status", "valor_cliente", "valor_guia",
            ])
            w.writerows(linhas)
        print("planilha:", a.csv_saida)


if __name__ == "__main__":
    main()
