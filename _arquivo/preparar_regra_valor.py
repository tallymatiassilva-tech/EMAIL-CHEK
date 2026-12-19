"""Localiza as ancoras da checagem de estado e valida o caso restante.

1. Mostra as linhas de pdf_reader.py e pipeline.py que ligam estado de
   campo a reprovacao, para o patch ter ancora real.
2. Chama pdf_reader.extrair_comprovante_cliente no PDF escaneado, para
   ver se o OCR do projeto le o valor de 20,81.
3. Conta quantas das 39 com valor em baixa confianca tambem tem data ok
   — essas liberariam so com a regra de valor.

Somente leitura.
"""
import importlib
import inspect
import json
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02

print("=" * 78)
print("1. ANCORAS DA CHECAGEM DE ESTADO")
print("=" * 78)
for arquivo in ("pdf_reader.py", "pipeline.py", "persistence.py"):
    p = Path(arquivo)
    if not p.is_file():
        print("  %s: nao encontrado" % arquivo)
        continue
    print()
    print("  --- %s ---" % arquivo)
    linhas = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    achou = False
    for i, l in enumerate(linhas, 1):
        b = l
        if any(k in b for k in ("CAMPO_BAIXA", "CAMPO_NAO_LIDO",
                                "NIVEIS", "obrigatorios =", "falta_obrig",
                                "campos_faltando", "estado_ok")):
            print("    L%-5d %s" % (i, l.strip()[:100]))
            achou = True
    if not achou:
        print("    nenhuma linha com CAMPO_BAIXA / obrigatorios")

print()
print("=" * 78)
print("2. O CASO ESCANEADO PELA FUNCAO DO PROJETO")
print("=" * 78)
try:
    import pdf_reader
    print("  assinatura:", inspect.signature(pdf_reader.extrair_comprovante_cliente))
except Exception as e:
    print("  nao importou:", e)
    pdf_reader = None

if pdf_reader:
    alvo = None
    for reg in db.listar():
        if reg.get("numero_remessa") == "10080682933625":
            alvo = reg
            break
    if not alvo:
        print("  remessa nao encontrada")
    else:
        caminho = alvo.get("caminho_comp_cliente")
        arq = Path(str(caminho))
        if not arq.is_file():
            arq = Path(PASTA_ANEXOS_PADRAO) / "10080682933625" / arq.name
        print("  arquivo:", arq.name, "| existe:", arq.is_file())
        print("  valor no banco:", alvo.get("valor_reembolso_cliente"))
        if arq.is_file():
            try:
                res = pdf_reader.extrair_comprovante_cliente(str(arq))
                if isinstance(res, dict):
                    campos = res.get("campos") or res
                    for chave in ("valor_reembolso", "data_reembolso",
                                  "cnpj_pagador", "nome_pagador", "autenticacao"):
                        if chave in campos:
                            print("    %-18s %r" % (chave, campos.get(chave)))
                    est = res.get("estados") or res.get("campos_estado")
                    if isinstance(est, dict):
                        print("    estados:")
                        for k, v in list(est.items())[:12]:
                            print("      %-20s %r" % (k, v))
                else:
                    print("    retorno:", repr(res)[:300])
            except Exception as e:
                print("    erro ao extrair:", type(e).__name__, e)

print()
print("=" * 78)
print("3. QUANTAS DAS 39 TEM DATA OK (liberariam so com a regra de valor)")
print("=" * 78)

liberariam = []
dependem_data = []

for reg in db.listar():
    if reg.get("status") != "INCOMPLETA":
        continue
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue
    v = reg.get("valor_reembolso_cliente")
    try:
        v = round(float(v), 2)
    except (TypeError, ValueError):
        continue
    g = reg.get("valor_guia") or reg.get("valor_pago_jadlog")
    try:
        g = round(float(g), 2)
    except (TypeError, ValueError):
        continue
    if abs(v - g) > TOL:
        continue

    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            continue
    if not isinstance(bruto, dict):
        continue
    alvo = Path(str(caminho)).name.lower()
    campos = {}
    for chave, valor in bruto.items():
        c = str(chave).lower()
        sem = c.replace("comprovante_cliente_", "", 1)
        if c == alvo or sem == alvo or c in alvo or alvo in c:
            if isinstance(valor, dict):
                campos = valor
            break
    estado_valor = str(campos.get("valor_reembolso") or "")
    if estado_valor.startswith("ok"):
        continue
    estado_data = str(campos.get("data_reembolso") or "")
    if estado_data.startswith("ok"):
        liberariam.append((reg.get("numero_remessa"), v, estado_valor, estado_data))
    else:
        dependem_data.append((reg.get("numero_remessa"), v, estado_data))

print("  liberariam com a regra de valor :", len(liberariam))
for remessa, v, ev, ed in liberariam[:30]:
    print("    %-18s %9.2f  valor:%-18s data:%s" % (remessa, v, ev[:18], ed[:14]))

print()
print("  ainda dependem do patch de data :", len(dependem_data))
for remessa, v, ed in dependem_data[:15]:
    print("    %-18s %9.2f  data:%s" % (remessa, v, ed[:22]))
if len(dependem_data) > 15:
    print("    ... e mais", len(dependem_data) - 15)
