"""Sonda por que o pagamento agrupado nao disparou no grupo do ibe.

Uso:
    python sonda_agrupamento.py            # analisa o grupo conhecido
    python sonda_agrupamento.py 18121604864288

Mostra, para cada remessa do grupo: status, cnpj_pagador, cnpj_cliente,
valores. Depois testa db.listar_pendentes_por_cnpj para o CNPJ dominante,
que e a consulta usada por _buscar_pendentes no motor de conciliacao.
"""
import sys
from collections import Counter

import config
import database as db

GRUPO = (
    "18121604864288", "18121604875291", "18121604883701", "18121604883720",
    "18121604888232", "18121604888950", "18121604896236", "18121604899700",
    "18121604915034", "18121604920635", "18121604920735", "18121604922539",
    "18121604926696", "18121604935245", "18121604936013",
)


def main():
    numeros = (sys.argv[1],) if len(sys.argv) > 1 else GRUPO

    print("=== constantes de status ===")
    for nome in sorted(dir(config.Status)):
        if nome.isupper():
            print("  Status.%s = %r" % (nome, getattr(config.Status, nome)))

    print()
    print("=== colunas disponiveis no registro ===")
    primeiro = db.buscar_por_remessa(numeros[0])
    if not primeiro:
        print("  remessa nao esta no banco:", numeros[0])
        return
    print(" ", ", ".join(sorted(primeiro.keys())))

    print()
    print("=== remessas do grupo ===")
    print("%-16s %-20s %-20s %-20s %-10s" %
          ("REMESSA", "STATUS", "CNPJ_PAGADOR", "CNPJ_CLIENTE", "VALOR_CLI"))
    print("-" * 92)

    por_cnpj = Counter()
    sem_pagador = 0
    for n in numeros:
        r = db.buscar_por_remessa(n)
        if not r:
            print("%-16s %s" % (n, "nao esta no banco"))
            continue
        pag = r.get("cnpj_pagador")
        cli = r.get("cnpj_cliente")
        if not pag:
            sem_pagador += 1
        por_cnpj[cli] += 1
        print("%-16s %-20s %-20s %-20s %-10s"
              % (n, str(r.get("status")), pag or "(vazio)",
                 cli or "(vazio)", r.get("valor_reembolso_cliente")))

    print()
    print("=== diagnostico do grupo ===")
    print("  remessas analisadas       :", len(numeros))
    print("  sem cnpj_pagador          :", sem_pagador)
    print("  cnpj_cliente distintos    :", len(por_cnpj))
    for cnpj, qtd in por_cnpj.most_common():
        print("     %-22s %d" % (cnpj or "(vazio)", qtd))

    dominante = por_cnpj.most_common(1)[0][0] if por_cnpj else None
    if not dominante:
        print()
        print("  ==> cnpj_cliente vazio em todas.")
        print("      _buscar_pendentes filtra por essa coluna, entao o motor")
        print("      nao tem como montar o grupo. Raiz confirmada.")
        return

    print()
    print("=== consulta usada por _buscar_pendentes ===")
    print("  cnpj_cliente:", dominante)
    try:
        pend = db.listar_pendentes_por_cnpj(dominante)
        print("  pendentes retornadas:", len(pend))
        for item in list(pend)[:20]:
            if isinstance(item, dict):
                print("     %-16s %-20s %s"
                      % (item.get("numero_remessa"), item.get("status"),
                         item.get("valor_reembolso_cliente")))
            else:
                print("     ", item)
    except Exception as e:
        print("  ERRO ao consultar:", e)

    print()
    print("=== quantas do grupo estao em status que o motor considera pendente ===")
    aceitos = Counter()
    for n in numeros:
        r = db.buscar_por_remessa(n)
        if r:
            aceitos[r.get("status")] += 1
    for s, q in aceitos.most_common():
        print("  %-24s %d" % (str(s) + ":", q))


if __name__ == "__main__":
    main()
