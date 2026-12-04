"""Raio-x das INCOMPLETA que sobraram depois do patch de data.

Le e nao grava nada. Responde:
1. Quantas travam por cada motivo, por contagem de texto.
2. Quais estao sem caminho de guia, e se tem comprovante.
3. Amostra de nomes de arquivo por grupo, para identificar layout.
"""
from collections import Counter, defaultdict
from pathlib import Path

import database as db

GRUPOS = (
    ("valor_reembolso", "Valor do reembolso"),
    ("data_reembolso", "Data do reembolso"),
    ("vencimento", "Vencimento"),
    ("valor_guia", "Valor da guia"),
    ("guia_ausente", "Guia fiscal"),
    ("valor_pago_jadlog", "Valor pago"),
    ("data_pagamento", "Data do pagamento"),
)

incompletas = [r for r in db.listar() if r.get("status") == "INCOMPLETA"]
print("total INCOMPLETA:", len(incompletas))
print()

contagem = Counter()
exemplos = defaultdict(list)

for reg in incompletas:
    motivo = str(reg.get("motivo_incompleta") or "")
    chave = "outro"
    for nome, rotulo in GRUPOS:
        if rotulo in motivo:
            chave = nome
            break
    contagem[chave] += 1

    arquivo = ""
    for campo in ("caminho_comp_cliente", "caminho_guia"):
        valor = reg.get(campo)
        if valor:
            arquivo = Path(str(valor)).name
            break
    if len(exemplos[chave]) < 8:
        exemplos[chave].append((reg.get("numero_remessa"), arquivo))

print("=" * 72)
print("BLOQUEIO POR CAMPO")
print("=" * 72)
for chave, n in contagem.most_common():
    print("  %-22s %3d" % (chave + ":", n))

print()
for chave, _ in contagem.most_common():
    if chave == "outro":
        continue
    print("-" * 72)
    print(chave.upper())
    for remessa, arquivo in exemplos[chave]:
        print("   %-18s %s" % (remessa, arquivo[:44]))
    print()

print("=" * 72)
print("SEM CAMINHO DE GUIA")
print("=" * 72)
sem_guia = [r for r in incompletas if not r.get("caminho_guia")]
for reg in sem_guia:
    comp = reg.get("caminho_comp_cliente")
    print("  %-18s comprovante: %-4s %s"
          % (reg.get("numero_remessa"),
             "sim" if comp else "nao",
             Path(str(comp)).name[:40] if comp else ""))

print()
print("=" * 72)
print("OUTROS MOTIVOS")
print("=" * 72)
for remessa, arquivo in exemplos.get("outro", []):
    print("  %-18s %s" % (remessa, arquivo[:44]))
