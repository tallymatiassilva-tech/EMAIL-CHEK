"""Diagnostico das AGUARDANDO_REEMBOLSO: falta leitura ou falta comprovante?

1. Quantas tem comprovante gravado no banco e quantas o arquivo existe.
2. Quantas nao tem caminho, mas a PASTA tem arquivo de comprovante.
3. Idade das remessas por mes de pagamento (antigas = suspeitas).
4. Nomes de arquivo mais comuns.

Somente leitura. A classificacao da pasta roda so numa amostra,
porque envolve OCR e e lenta.
"""
from collections import Counter
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO, TipoDoc
from document_classifier import classificar

AGUARDANDO = "AGUARDANDO_REEMBOLSO"
LIMITE_OCR = 30          # pastas classificadas de fato
EXT_IMG = {".jpeg", ".jpg", ".png", ".gif", ".bmp", ".tiff", ".tif"}

regs = [r for r in db.listar() if r.get("status") == AGUARDANDO]
print("=" * 76)
print("TOTAL AGUARDANDO:", len(regs))
print("=" * 76)

com_arquivo = sem_caminho = arquivo_sumiu = 0
pasta_vazia = pasta_com_arquivo = 0
por_mes = Counter()
nomes = Counter()
sem_caminho_lista = []

for r in regs:
    remessa = r.get("numero_remessa")
    caminho = r.get("caminho_comp_cliente")

    if caminho:
        p = Path(str(caminho))
        if p.is_file():
            com_arquivo += 1
        else:
            arquivo_sumiu += 1
        nomes[Path(str(caminho)).name[:40]] += 1
    else:
        sem_caminho += 1
        sem_caminho_lista.append(remessa)
        pasta = Path(PASTA_ANEXOS_PADRAO) / str(remessa)
        if pasta.is_dir():
            arquivos = [f for f in pasta.iterdir() if f.is_file()]
            if arquivos:
                pasta_com_arquivo += 1
            else:
                pasta_vazia += 1

    por_mes[str(r.get("data_pagamento_jadlog") or "(sem data)")[:7]] += 1

print()
print("1. COMPROVANTE NO BANCO")
print("   com arquivo no disco    : %4d" % com_arquivo)
print("   caminho gravado, sumiu  : %4d" % arquivo_sumiu)
print("   sem caminho gravado     : %4d" % sem_caminho)
print()
print("   dessas sem caminho:")
print("     pasta tem algum arquivo: %4d  <-- candidatas a leitura perdida" % pasta_com_arquivo)
print("     pasta vazia            : %4d" % pasta_vazia)

print()
print("2. IDADE POR MES DE PAGAMENTO")
for mes in sorted(por_mes):
    print("   %-10s %4d" % (mes, por_mes[mes]))

print()
print("3. NOMES MAIS COMUNS (comprovante gravado)")
for nome, n in nomes.most_common(12):
    print("   %4d  %s" % (n, nome))

print()
print("4. AMOSTRA: A PASTA TEM COMPROVANTE QUE O APP NAO VIU?")
print("   (classificando ate %d pastas sem caminho gravado)" % LIMITE_OCR)
achadas = 0
for remessa in sem_caminho_lista[:LIMITE_OCR]:
    pasta = Path(PASTA_ANEXOS_PADRAO) / str(remessa)
    if not pasta.is_dir():
        continue
    for f in sorted(pasta.iterdir()):
        if not f.is_file():
            continue
        try:
            tipo, conf = classificar(f)
        except Exception:
            continue
        if tipo == TipoDoc.COMP_CLIENTE:
            achadas += 1
            print("   %-18s %-40s conf %.0f" % (remessa, f.name[:40], conf))
            break
print()
print("   comprovantes encontrados na amostra:", achadas, "de", LIMITE_OCR)
if achadas:
    print("   >>> ha leitura perdida: vale investir no comprovante do cliente")
else:
    print("   >>> nada encontrado: o numero alto e ausencia de pagamento, nao leitura")

print()
print("5. AMOSTRA DE NOMES DE ARQUIVO NAS PASTAS SEM CAMINHO")
tipos_ext = Counter()
for remessa in sem_caminho_lista[:200]:
    pasta = Path(PASTA_ANEXOS_PADRAO) / str(remessa)
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if f.is_file():
            tipos_ext[f.suffix.lower()] += 1
for ext, n in tipos_ext.most_common():
    marca = "  (foto de celular)" if ext in EXT_IMG else ""
    print("   %-8s %4d%s" % (ext or "(sem ext)", n, marca))
