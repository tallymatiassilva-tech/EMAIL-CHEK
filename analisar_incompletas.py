"""Diagnostica as remessas INCOMPLETA que ja tem comprovante do cliente.

Uso:
    python analisar_incompletas.py
    python analisar_incompletas.py --detalhe
    python analisar_incompletas.py --duplicados
    python analisar_incompletas.py --csv _incompletas.csv

Mostra, para cada remessa com arquivo comprovante_cliente_*, quais
campos ficaram sem leitura ou com baixa confianca, e agrega por campo.
Detecta tambem o mesmo comprovante repetido em remessas diferentes.

Somente leitura.
"""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg",
    "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png",
    "comprovante_cliente_*.pdf",
)

CAMPOS_CLIENTE = (
    "valor_reembolso",
    "data_reembolso",
    "cnpj_pagador",
    "nome_pagador",
    "autenticacao",
)


def achar_comprovante(pasta):
    for p in PADROES:
        achado = next(pasta.glob(p), None)
        if achado:
            return achado
    return None


def carregar_estados(reg):
    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return {}
    return bruto if isinstance(bruto, dict) else {}


def estados_do_arquivo(estados, nome):
    alvo = (nome or "").lower()
    for chave, valor in estados.items():
        if alvo and alvo in str(chave).lower():
            return valor if isinstance(valor, dict) else {}
    return {}


def eh_problema(estado):
    texto = str(estado or "").lower()
    if not texto:
        return True
    return not texto.startswith("ok")


def preflight():
    print("=== preflight ===")
    arq = Path("pdf_reader.py")
    if not arq.is_file():
        print("  pdf_reader.py nao esta nesta pasta")
        return
    fonte = arq.read_text(encoding="utf-8-sig", errors="ignore")
    if "_data_extenso" in fonte:
        print("  data por extenso: APLICADO")
    else:
        print("  data por extenso: NAO APLICADO")
        print("     remessas com data por extenso ficam INCOMPLETA por data_reembolso")
    if 'r"^v{1,3}alor' in fonte:
        print("  tolerancia a Vvalor: APLICADO")
    else:
        print("  tolerancia a Vvalor: NAO APLICADO")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--detalhe", action="store_true")
    ap.add_argument("--duplicados", action="store_true")
    ap.add_argument("--csv", dest="csv_saida")
    a = ap.parse_args()

    preflight()
    print()

    raiz = Path(PASTA_ANEXOS_PADRAO)
    por_campo = collections.Counter()
    por_status = collections.Counter()
    linhas = []
    por_hash = collections.defaultdict(list)

    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        arquivo = achar_comprovante(pasta)
        if not arquivo:
            continue

        status = reg.get("status")
        por_status[status] += 1

        try:
            h = hashlib.sha256(arquivo.read_bytes()).hexdigest()
            por_hash[h].append((pasta.name, arquivo.name, arquivo.stat().st_size))
        except OSError:
            h = ""

        estados = estados_do_arquivo(carregar_estados(reg), arquivo.name)
        falhas = [
            campo for campo, estado in estados.items() if eh_problema(estado)
        ]

        if status == "INCOMPLETA":
            if falhas:
                for campo in falhas:
                    por_campo[campo] += 1
            else:
                por_campo["(sem estado registrado)"] += 1

        linhas.append(
            {
                "remessa": pasta.name,
                "status": status,
                "arquivo": arquivo.name,
                "bytes": arquivo.stat().st_size,
                "hash": h[:12],
                "campos_falhos": ", ".join(sorted(falhas)) or "-",
                "valor_guia": reg.get("valor_guia"),
                "valor_jadlog": reg.get("valor_pago_jadlog"),
                "valor_cliente": reg.get("valor_reembolso_cliente"),
                "data_cliente": reg.get("data_reembolso_cliente"),
            }
        )

    print("=== 1. REMESSAS COM ARQUIVO DE COMPROVANTE ===")
    print("   total:", len(linhas))
    for s, n in por_status.most_common():
        print("   %-22s %d" % (str(s) + ":", n))

    print()
    print("=== 2. CAMPOS QUE FALHARAM (so status INCOMPLETA) ===")
    if not por_campo:
        print("   nenhuma falha de campo registrada")
    else:
        for campo, n in por_campo.most_common():
            print("   %-28s %d" % (campo + ":", n))

    print()
    print("=== 3. ARQUIVOS REPETIDOS ENTRE REMESSAS ===")
    repetidos = {h: v for h, v in por_hash.items() if len(v) > 1 and h}
    if not repetidos:
        print("   nenhum")
    else:
        for h, itens in sorted(repetidos.items(), key=lambda x: -len(x[1])):
            print()
            print("   hash %s | %d remessas | %d bytes"
                  % (h[:12], len(itens), itens[0][2]))
            print("      arquivo:", itens[0][1])
            for rem, _, _ in itens[:20]:
                print("      -", rem)

    if a.detalhe:
        print()
        print("=== 4. DETALHE ===")
        for l in linhas:
            if l["status"] != "INCOMPLETA":
                continue
            print()
            print("%s  %s" % (l["remessa"], l["status"]))
            print("   arquivo :", l["arquivo"][:60])
            print("   falhos  :", l["campos_falhos"])
            print("   guia    :", l["valor_guia"], "| jadlog:", l["valor_jadlog"])
            print("   cliente :", l["valor_cliente"], "| data:", l["data_cliente"])

    if a.csv_saida:
        with open(a.csv_saida, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(linhas[0].keys()), delimiter=";")
            w.writeheader()
            w.writerows(linhas)
        print()
        print("planilha:", a.csv_saida)


if __name__ == "__main__":
    main()
