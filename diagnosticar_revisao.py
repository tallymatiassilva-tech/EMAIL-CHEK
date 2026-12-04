"""Por que as cinco de REVISAO_MANUAL nao fecharam com CONFERIDO.

Le os cinco registros, mostra os valores dos dois lados e, quando o
comprovante da Jadlog existe, procura valor em formato com ponto decimal.
Tambem le o ultimo evento do historico, para ver qual lado reprovou.

Somente leitura.
"""
import re
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

RE_REAL = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*\.\d{2})")
RE_VIRGULA = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def texto_de(arq):
    try:
        import fitz
        doc = fitz.open(str(arq))
        bruto = "\n".join(pg.get_text() for pg in doc)
        doc.close()
        if len(bruto.strip()) >= getattr(config, "OCR_MIN_CHARS_PDF", 80):
            return bruto
    except Exception:
        pass
    return ""


def num(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "None"


alvos = [
    r for r in db.listar()
    if r.get("status") == "REVISAO_MANUAL"
]

print("=" * 78)
print("REVISAO_MANUAL NA BASE:", len(alvos))
print("=" * 78)

for reg in alvos:
    remessa = reg.get("numero_remessa")
    print()
    print("-" * 78)
    print(remessa, "|", reg.get("cliente"))
    print("-" * 78)
    print("  valor_guia           :", num(reg.get("valor_guia")))
    print("  valor_pago_jadlog    :", num(reg.get("valor_pago_jadlog")))
    print("  valor_reembolso_cli  :", num(reg.get("valor_reembolso_cliente")))
    print("  data_pagamento_jadlog:", reg.get("data_pagamento_jadlog"))
    print("  data_reembolso_cli   :", reg.get("data_reembolso_cliente"))
    print("  score                :", reg.get("score"))
    print("  motivo_incompleta    :", reg.get("motivo_incompleta"))
    print("  comp_jadlog gravado  :",
          "sim" if reg.get("caminho_comp_jadlog") else "NAO")

    for chave, lado in (
        ("caminho_comp_jadlog", "JADLOG"),
        ("caminho_comp_cliente", "CLIENTE"),
    ):
        arq = resolver(reg.get(chave) or "", remessa)
        if arq is None:
            print("  %-7s arquivo        : nao localizado" % lado)
            continue
        bruto = texto_de(arq)
        if not bruto.strip():
            print("  %-7s arquivo        : %s (sem texto)" % (lado, arq.name))
            continue
        ponto = RE_REAL.findall(bruto)
        virgula = RE_VIRGULA.findall(bruto)
        print("  %-7s arquivo        : %s" % (lado, arq.name))
        print("  %-7s R$ com ponto    : %s" % (lado, ", ".join(ponto[:4]) or "nenhum"))
        print("  %-7s valor com virgula: %s" % (lado, ", ".join(virgula[:4]) or "nenhum"))

print()
print("=" * 78)
print("ULTIMO EVENTO DE CONCILIACAO")
print("=" * 78)
for reg in alvos:
    remessa = reg.get("numero_remessa")
    try:
        hist = db.historico_remessa(remessa) or []
    except Exception as e:
        print("  %s: sem historico (%s)" % (remessa, e))
        continue
    if not hist:
        print("  %s: nenhum evento" % remessa)
        continue
    ultimo = hist[-1]
    print("  %-18s %s -> %s | camada %s | motivo: %s"
          % (remessa,
             ultimo.get("status_anterior"),
             ultimo.get("status_novo"),
             ultimo.get("camada"),
             str(ultimo.get("motivo") or "")[:40]))
