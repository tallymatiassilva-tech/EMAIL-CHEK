"""Mostra o efeito do reprocessamento nos comprovantes vinculados.

Uso:
    python status_vinculos.py
    python status_vinculos.py --detalhe

Le a pasta das remessas, cruza com o banco e mostra:
- contagem geral por status;
- para cada remessa que tem arquivo comprovante_cliente_*, o status
  atual e quais campos ficaram pendentes.

Somente leitura.
"""
import argparse
import collections
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg",
    "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png",
    "comprovante_cliente_*.pdf",
)

RÓTULOS = {
    "valor_reembolso": "valor do reembolso",
    "data_reembolso": "data do reembolso",
    "cnpj_pagador": "CNPJ do pagador",
    "nome_pagador": "nome do pagador",
}


def tem_comprovante(pasta):
    return any(next(pasta.glob(p), None) for p in PADROES)


def pendencias(reg):
    try:
        import pipeline
        return pipeline._pendencias_de_documento(reg) or []
    except Exception:
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--detalhe", action="store_true")
    a = ap.parse_args()

    raiz = Path(PASTA_ANEXOS_PADRAO)
    if not raiz.is_dir():
        raise SystemExit("pasta nao encontrada: " + str(raiz))

    geral = collections.Counter()
    vinculados = []
    total = 0

    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        total += 1
        status = reg.get("status")
        geral[status] += 1
        if tem_comprovante(pasta):
            vinculados.append((pasta.name, reg))

    print("remessas no banco:", total)
    print()
    print("por status:")
    for s, n in geral.most_common():
        print("  %-26s %4d" % (str(s) + ":", n))

    print()
    print("=" * 74)
    print("REMESSAS COM ARQUIVO DE COMPROVANTE DO CLIENTE:", len(vinculados))
    print("=" * 74)

    por_status = collections.Counter(r.get("status") for _, r in vinculados)
    print()
    for s, n in por_status.most_common():
        print("  %-26s %4d" % (str(s) + ":", n))

    sem_caminho = [n for n, r in vinculados if not r.get("caminho_comp_cliente")]
    if sem_caminho:
        print()
        print("  ATENCAO: %d tem arquivo na pasta mas caminho_comp_cliente vazio:"
              % len(sem_caminho))
        for n in sem_caminho[:10]:
            print("     ", n)

    if not a.detalhe:
        print()
        print("  use --detalhe para ver campo pendente de cada uma.")
        return

    print()
    print("=" * 74)
    print("DETALHE")
    print("=" * 74)
    for numero, reg in vinculados:
        status = reg.get("status")
        pend = pendencias(reg)
        marca = "" if status == "CONFERIDO" else "  <=="
        print()
        print("%s  %s%s" % (numero, status, marca))
        if reg.get("caminho_comp_cliente"):
            print("   comprovante :", Path(reg["caminho_comp_cliente"]).name)
        if pend:
            for p in pend:
                if isinstance(p, dict):
                    print("   pendente    :", p.get("descricao") or p)
                else:
                    print("   pendente    :", p)
        else:
            print("   pendente    : nada")


if __name__ == "__main__":
    main()
