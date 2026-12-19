"""Levanta o que fazer para CNPJ do comprovante deixar de reprovar.

Nao altera nada. Responde tres perguntas:
1. Quais campos o codigo trata como obrigatorios, e onde.
2. comparar_cnpjs marca divergencia quando o comprovante nao tem CNPJ?
3. Quantas INCOMPLETA liberariam se CNPJ (e acessorios) parassem de bloquear.
"""
import collections
import json
import re
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

PADROES = (
    "comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png", "comprovante_cliente_*.pdf",
)
ACESSORIOS = {
    "cnpj_pagador", "cnpj_comprovante", "cnpj",
    "nome_pagador", "autenticacao", "beneficiario",
}


def achar(pasta):
    for p in PADROES:
        a = next(pasta.glob(p), None)
        if a:
            return a
    return None


def estado_de(reg, nome_arquivo):
    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            return {}
    if not isinstance(bruto, dict):
        return {}
    alvo = (nome_arquivo or "").lower()
    sem = alvo.replace("comprovante_cliente_", "", 1)
    for chave, valor in bruto.items():
        c = str(chave).lower()
        if c == alvo or c == sem or (alvo and (c in alvo or alvo in c)):
            return valor if isinstance(valor, dict) else {}
    return {}


def nivel(e):
    t = str(e or "").lower()
    if not t:
        return "ausente"
    if t.startswith("ok"):
        return "ok"
    if "baixa" in t:
        return "baixa"
    return "nao_lido"


print("=" * 76)
print("1. CONSTANTES DE OBRIGATORIEDADE NO CONFIG")
print("=" * 76)
achou = False
for nome in sorted(dir(config)):
    if any(k in nome.upper() for k in ("OBRIGAT", "CAMPOS_", "EXIGID")):
        valor = getattr(config, nome)
        if callable(valor) or isinstance(valor, type):
            continue
        print("  %s = %r" % (nome, valor))
        achou = True
if not achou:
    print("  nenhuma constante com OBRIGAT/CAMPOS/EXIGID no config")

print()
print("=" * 76)
print("2. ONDE O CODIGO LIGA CNPJ A REPROVACAO")
print("=" * 76)
for arquivo in ("pdf_reader.py", "pipeline.py", "conciliation_engine.py"):
    p = Path(arquivo)
    if not p.is_file():
        print("  %s: nao encontrado" % arquivo)
        continue
    print()
    print("  --- %s ---" % arquivo)
    linhas = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    achou_linha = False
    for i, l in enumerate(linhas, 1):
        b = l.lower()
        if "cnpj" not in b:
            continue
        if not any(k in b for k in ("obrigat", "nao_lido", "motivo",
                                    "pendenc", "reprov", "incomplet")):
            continue
        print("    L%-5d %s" % (i, l.strip()[:104]))
        achou_linha = True
    if not achou_linha:
        print("    nenhuma linha de cnpj ligada a obrigatoriedade")

print()
print("=" * 76)
print("3. comparar_cnpjs TRATA AUSENCIA COMO DIVERGENCIA?")
print("=" * 76)
motor = Path("conciliation_engine.py")
if motor.is_file():
    linhas = motor.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    ini = None
    for i, l in enumerate(linhas):
        if l.startswith("def comparar_cnpjs"):
            ini = i
            break
    if ini is None:
        print("  funcao nao encontrada")
    else:
        fim = ini + 1
        while fim < len(linhas) and not linhas[fim].startswith("def "):
            fim += 1
        for i in range(ini, min(fim, ini + 48)):
            print("  %4d | %s" % (i + 1, linhas[i]))
else:
    print("  conciliation_engine.py nao encontrado")

print()
print("=" * 76)
print("4. IMPACTO: QUANTAS INCOMPLETA LIBERARIAM")
print("=" * 76)

assinaturas = collections.Counter()
liberariam = []
detalhe_libera = []

for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not pasta.is_dir():
        continue
    reg = db.buscar_por_remessa(pasta.name)
    if not reg or reg.get("status") != "INCOMPLETA":
        continue
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue

    nome = Path(str(caminho)).name
    campos = estado_de(reg, nome)
    if not campos:
        arq = achar(pasta)
        campos = estado_de(reg, arq.name) if arq else {}
    if not campos:
        assinaturas[("SEM_ESTADO",)] += 1
        continue

    falhos = frozenset(
        c for c, e in campos.items() if nivel(e) != "ok"
    )
    assinaturas[tuple(sorted(falhos))] += 1

    if not falhos:
        liberariam.append(pasta.name)
        detalhe_libera.append((pasta.name, "nenhum campo falho", reg))
    elif falhos <= ACESSORIOS:
        liberariam.append(pasta.name)
        detalhe_libera.append(
            (pasta.name, "so acessorio: " + ",".join(sorted(falhos)), reg)
        )

print("  assinaturas de campos falhos entre as INCOMPLETA com comprovante:")
print()
for assin, n in assinaturas.most_common(18):
    rotulo = ", ".join(assin) if assin else "(nenhum)"
    print("    %3d  %s" % (n, rotulo[:96]))

print()
print("  liberariam se CNPJ e acessorios deixassem de bloquear: %d"
      % len(liberariam))
print()
for remessa, motivo, reg in detalhe_libera[:40]:
    print("    %-18s %-46s guia %s"
          % (remessa, motivo[:46], reg.get("valor_guia")))
if len(detalhe_libera) > 40:
    print("    ... e mais %d" % (len(detalhe_libera) - 40))
