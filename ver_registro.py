"""As tres regioes do pipeline que o mapeamento precisa.

A. L1120-1160 - dicionario com "data_vencimento": "data_vencimento"
B. L630-700   - onde registro[...] e preenchido a partir dos documentos
C. L855-895   - onde registro e gravado

Mostra tambem os nomes de variavel que guardam os documentos extraidos,
para o patch saber de onde ler autenticacao, nosso_numero e id_transacao.

Somente leitura.
"""
import re
from pathlib import Path

ALVO = Path("pipeline.py")
FAIXAS = [
    ("A. DICIONARIO DE NOMES (candidato a mapa campo->coluna)", 1115, 1165),
    ("B. ONDE registro E PREENCHIDO", 625, 700),
    ("C. ONDE O REGISTRO E GRAVADO", 850, 895),
]

linhas = ALVO.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
print("pipeline.py:", len(linhas), "linhas")

def funcao_de(indice):
    for i in range(indice, -1, -1):
        if linhas[i].startswith("def "):
            return linhas[i].strip()[:66]
    return "(topo)"

for titulo, ini, fim in FAIXAS:
    print()
    print("=" * 78)
    print(titulo)
    print("=" * 78)
    print("  funcao:", funcao_de(max(0, ini - 1)))
    print()
    for i in range(max(0, ini - 1), min(len(linhas), fim)):
        t = linhas[i].rstrip()
        if t.strip():
            print("%5d | %s" % (i + 1, t[:92]))

print()
print("=" * 78)
print("D. VARIAVEIS COM DADOS DE DOCUMENTO")
print("=" * 78)
padrao = re.compile(r"\b(campos|documentos|docs|comp_cliente|comp_jadlog|guia)\b")
vistos = {}
for i, linha in enumerate(linhas, 1):
    for m in padrao.finditer(linha):
        vistos.setdefault(m.group(1), []).append(i)
for nome, ocorrencias in sorted(vistos.items()):
    print("  %-14s %3d ocorrencia(s)  primeiras: %s"
          % (nome, len(ocorrencias), ocorrencias[:6]))
