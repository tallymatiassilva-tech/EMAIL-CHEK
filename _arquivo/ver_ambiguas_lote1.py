"""Onde a guia de 37,24 aparece, e se o mesmo padrao se repete no cliente.

A guia de 37,24 da pasta 18249200595902 parece ser da remessa
18249200606204, que esta no mesmo lote com esse valor. Este script
verifica em quantas pastas cada guia aparece por valor.

Somente leitura.
"""
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc
from document_classifier import classificar

LOTE = 1
TOL = 0.02

with db.cursor() as cur:
    cur.execute(
        "SELECT l.numero_remessa, l.valor_declarado, r.cnpj_cliente, r.cliente "
        "FROM lote_remessas l JOIN reembolsos r "
        "ON r.numero_remessa = l.numero_remessa WHERE l.lote_id = ?",
        (LOTE,))
    remessas = [dict(r) for r in cur.fetchall()]

por_cliente = defaultdict(list)
for r in remessas:
    por_cliente[(r["cnpj_cliente"] or "?", r["cliente"] or "")].append(r)

print("=" * 74)
print("CLIENTES COM MAIS DE UMA REMESSA NO LOTE")
print("=" * 74)
for (cnpj, nome), lista in sorted(por_cliente.items(),
                                  key=lambda kv: -len(kv[1])):
    if len(lista) < 2:
        continue
    print()
    print("  %s  %s" % (nome[:44], cnpj))
    for r in sorted(lista, key=lambda x: x["numero_remessa"]):
        pasta = Path(PASTA_ANEXOS_PADRAO) / r["numero_remessa"]
        guias = []
        if pasta.is_dir():
            vistos = set()
            for arq in sorted(pasta.iterdir()):
                if not arq.is_file() or arq.suffix.lower() != ".pdf":
                    continue
                try:
                    h = hashlib.sha256(arq.read_bytes()).hexdigest()
                except OSError:
                    continue
                if h in vistos:
                    continue
                vistos.add(h)
                try:
                    if classificar(arq)[0] != TipoDoc.GUIA:
                        continue
                    v = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA).get("valor_guia")
                except Exception:
                    continue
                if v:
                    guias.append(float(v))
        alvo = float(r["valor_declarado"] or 0)
        tem_alvo = any(abs(g - alvo) <= TOL for g in guias)
        print("     %-16s declara %8.2f | guias %d %s | %s"
              % (r["numero_remessa"], alvo, len(guias),
                 [("%.2f" % g) for g in guias],
                 "OK" if tem_alvo and len(guias) <= 1
                 else ("AMBIGUA" if len(guias) > 1
                       else "SEM GUIA DO DECLARADO")))
print()
print("  AMBIGUA = mais de uma guia na pasta: o pipeline pode pegar a errada.")
print("  Como as guias sao do mesmo cliente, checar CNPJ nao detecta.")
