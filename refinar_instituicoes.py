"""Refino: identificar os 24 comprovantes que ainda ficaram sem instituicao.

Usa cache_textos.json. NAO le PDF, NAO grava no banco, NAO altera nada.

O QUE FAZ
  1. Lista os 24 com 600 caracteres de texto real, para leitura humana.
  2. Testa assinaturas candidatas novas contra todos os 190 analisados,
     medindo quantos cada uma resolve e se gera falso positivo.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CACHE = Path("cache_textos.json")
if not CACHE.is_file():
    raise SystemExit("cache_textos.json nao existe. Rode calibrar_instituicoes.py antes.")

cache = json.loads(CACHE.read_text(encoding="utf-8"))

BANCOS = {
    "ITAU": [r"ita[uú]\s*unibanco", r"banco\s+ita[uú]"],
    "BANCO_DO_BRASIL": [r"banco\s+do\s+brasil", r"bb\s*tecnologia"],
    "CAIXA": [r"caixa\s+econ[oô]mica"],
    "BRADESCO": [r"bradesco"],
    "SANTANDER": [r"santander"],
    "NUBANK": [r"nubank", r"nu\s+pagamentos"],
    "INTER": [r"banco\s+inter"],
    "C6": [r"\bc6\s*bank\b"],
    "PICPAY": [r"picpay"],
    "MERCADO_PAGO": [r"mercado\s+pago"],
    "SICOOB": [r"sicoob"],
    "SICREDI": [r"sicredi"],
    "VIACREDI": [r"viacredi", r"institui[cç][aã]o\s+coop\s+viacredi"],
    "AILOS": [r"\bailos\b"],
    "CRESOL": [r"cresol"],
    "UNICRED": [r"unicred"],
    "BANRISUL": [r"banrisul"],
    "SAFRA": [r"\bsafra\b"],
}
BB_ALIAS = [r"entre\s+contas\s+correntes\s+bb", r"\bbb\b", r"banco\s+do\s+brasil\s+s/?a"]

# candidatos a testar: nome -> padrao
CANDIDATOS = {
    "ITAU (rodape 40901685)": r"4090\s*1685",
    "ITAU (comprovante transferencia)": r"comprovante\s+de\s+transfer[eê]ncia",
    "ITAU (agencia/conta itau)": r"ag[eê]ncia[:\s]*\d{3,5}",
    "VIACREDI": r"viacredi",
    "AILOS": r"\bailos\b",
    "CRESOL": r"cresol",
}


def inst_de(t):
    achados = [n for n, pats in BANCOS.items() if any(re.search(p, t) for p in pats)]
    if not achados and any(re.search(p, t) for p in BB_ALIAS):
        achados = ["BANCO_DO_BRASIL"]
    return achados


sem_inst = []
for chave, t in cache.items():
    if len(t) < 40:
        continue
    if not inst_de(t):
        sem_inst.append((chave, t))

print("comprovantes com texto e sem instituicao: %d" % len(sem_inst))
print("=" * 78)

for i, (chave, t) in enumerate(sem_inst, 1):
    nome = Path(chave).name
    print()
    print("--- %d) %s" % (i, nome))
    print("    %s" % t[:600].replace("\n", " "))

print()
print("=" * 78)
print("TESTE DAS ASSINATURAS CANDIDATAS (sobre os %d sem instituicao)" % len(sem_inst))
print("=" * 78)

for rotulo, pat in CANDIDATOS.items():
    acertos = sum(1 for _, t in sem_inst if re.search(pat, t))
    total_geral = sum(1 for t in cache.values() if len(t) >= 40 and re.search(pat, t))
    print("  %-36s resolve %2d de %d   (aparece em %d no total)"
          % (rotulo, acertos, len(sem_inst), total_geral))

print()
print("LEITURA: 'resolve' alto e 'aparece no total' proximo disso significa")
print("assinatura especifica. Se 'aparece no total' for muito maior que")
print("'resolve', a assinatura e generica e gera falso positivo.")
print()
print("fim. nada foi alterado.")
