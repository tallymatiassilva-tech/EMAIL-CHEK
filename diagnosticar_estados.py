"""Corrige a leitura de campos_estado e mostra os campos obrigatorios.

O diagnostico anterior procurava o nome do arquivo dentro da chave do
banco. Como o arquivo copiado ganhou o prefixo "comprovante_cliente_",
a comparacao falhava e 16 remessas apareciam sem estado registrado.

Uso:
    python diagnosticar_estados.py
    python diagnosticar_estados.py --todos
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import database as db
import config
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg",
    "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png",
    "comprovante_cliente_*.pdf",
)


def achar_comprovante(pasta):
    for p in PADROES:
        achado = next(pasta.glob(p), None)
        if achado:
            return achado
    return None


def carregar(reg):
    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return {}
    return bruto if isinstance(bruto, dict) else {}


def estados_de(estados, nome):
    """Casa o nome do arquivo com a chave gravada, nas duas direcoes.

    A chave no banco e o nome ORIGINAL do anexo. O arquivo na pasta
    ganhou o prefixo comprovante_cliente_. Por isso compara tambem a
    chave contida no nome, e remove o prefixo antes de tentar de novo.
    """
    alvo = (nome or "").lower()
    if not alvo:
        return {}, ""
    sem_prefixo = alvo.replace("comprovante_cliente_", "", 1)

    for chave, valor in estados.items():
        c = str(chave).lower()
        if c == alvo or c == sem_prefixo or c in alvo or alvo in c:
            return (valor if isinstance(valor, dict) else {}), str(chave)

    return {}, ""


def obrigatorios():
    """Procura no config quais campos cada tipo exige."""
    achados = {}
    for nome in dir(config):
        valor = getattr(config, nome)
        if "OBRIGAT" not in nome.upper():
            continue
        achados[nome] = valor
    return achados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--todos", action="store_true")
    a = ap.parse_args()

    obrig = obrigatorios()
    print("=" * 70)
    print("CAMPOS OBRIGATORIOS POR TIPO (lido do config)")
    print("=" * 70)
    if not obrig:
        print("  nenhuma constante com OBRIGAT encontrada no config")
    for nome, valor in obrig.items():
        print("  %s = %r" % (nome, valor))

    print()
    print("=" * 70)
    print("ESTADOS DAS REMESSAS COM COMPROVANTE DO CLIENTE")
    print("=" * 70)

    por_campo = Counter()
    sem_estado = 0

    for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        arq = achar_comprovante(pasta)
        if not arq:
            continue

        estados, chave = estados_de(carregar(reg), arq.name)
        if not estados:
            sem_estado += 1
            print()
            print("%s  %s" % (pasta.name, reg.get("status")))
            print("   arquivo :", arq.name[:60])
            print("   estado  : NAO ENCONTRADO no banco")
            continue

        falhas = [
            c for c, e in estados.items()
            if not str(e or "").lower().startswith("ok")
        ]
        for c in falhas:
            por_campo[c] += 1

        if a.todos or reg.get("status") == "INCOMPLETA":
            print()
            print("%s  %s" % (pasta.name, reg.get("status")))
            print("   arquivo :", arq.name[:60])
            print("   chave   :", chave[:60])
            print("   falhas  :", ", ".join(sorted(falhas)) or "-")

    print()
    print("=" * 70)
    print("RESUMO")
    print("=" * 70)
    print("  remessas sem estado localizado:", sem_estado)
    print()
    for c, n in por_campo.most_common():
        print("  %-24s %d" % (c + ":", n))


if __name__ == "__main__":
    main()
