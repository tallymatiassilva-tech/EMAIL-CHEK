"""Verifica se comprovantes repetidos em varias remessas sao agrupamento.

Soma as guias das remessas que compartilham o mesmo arquivo de
comprovante e compara com o valor lido do comprovante. Bate no centavo
= pagamento agrupado legitimo. Nao bate = vinculo errado.

Somente leitura.
"""
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg",
    "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png",
    "comprovante_cliente_*.pdf",
)
TOLERANCIA = 0.02


def achar_comprovante(pasta):
    for p in PADROES:
        achado = next(pasta.glob(p), None)
        if achado:
            return achado
    return None


def num(valor):
    try:
        return float(valor) if valor is not None else None
    except (TypeError, ValueError):
        return None


def main():
    grupos = defaultdict(list)

    for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        arq = achar_comprovante(pasta)
        if not arq:
            continue
        h = hashlib.sha256(arq.read_bytes()).hexdigest()
        grupos[h].append((pasta.name, reg, arq))

    repetidos = {h: v for h, v in grupos.items() if len(v) > 1}
    print("arquivos unicos com comprovante:", len(grupos))
    print("comprovantes repetidos          :", len(repetidos))

    if not repetidos:
        print()
        print("nenhum comprovante repetido entre remessas.")
        return

    confirmados = suspeitos = 0

    for h, itens in sorted(repetidos.items(), key=lambda x: -len(x[1])):
        nome = itens[0][2].name
        print()
        print("=" * 74)
        print("COMPROVANTE:", nome[:60])
        print("hash:", h[:16], "|", len(itens), "remessas")
        print("=" * 74)

        soma = 0.0
        faltando = []
        lidos = set()

        for numero, reg, _ in itens:
            guia = num(reg.get("valor_guia"))
            cliente = num(reg.get("valor_reembolso_cliente"))
            if guia is None:
                faltando.append(numero)
            else:
                soma += guia
            if cliente is not None:
                lidos.add(round(cliente, 2))
            print("   %-18s guia %10s | cliente %10s | %s"
                  % (numero,
                     "%.2f" % guia if guia is not None else "-",
                     "%.2f" % cliente if cliente is not None else "-",
                     reg.get("status")))

        soma = round(soma, 2)
        print()
        print("   soma das guias      : %.2f" % soma)
        print("   valores lidos       : %s"
              % (", ".join("%.2f" % v for v in sorted(lidos)) or "nenhum"))

        if faltando:
            print("   ATENCAO: %d sem valor_guia: %s"
                  % (len(faltando), ", ".join(faltando[:5])))

        if len(lidos) != 1:
            print()
            print("   RESULTADO: INCONCLUSIVO")
            print("   O comprovante nao tem um valor unico lido.")
            continue

        valor_doc = lidos.pop()
        diff = round(abs(soma - valor_doc), 2)

        if diff <= TOLERANCIA:
            confirmados += 1
            print()
            print("   RESULTADO: AGRUPAMENTO CONFIRMADO")
            print("   soma das guias == valor do comprovante (diferenca %.2f)" % diff)
            print("   => o pagamento cobre as %d remessas juntas" % len(itens))
            print("   => status correto seria PAGAMENTO_AGRUPADO")
        else:
            suspeitos += 1
            print()
            print("   RESULTADO: NAO FECHA")
            print("   soma %.2f vs comprovante %.2f | diferenca %.2f"
                  % (soma, valor_doc, diff))
            print("   => pode ser vinculo errado; confira o e-mail de origem")

    print()
    print("=" * 74)
    print("agrupamentos confirmados:", confirmados)
    print("grupos que nao fecham   :", suspeitos)


if __name__ == "__main__":
    main()
