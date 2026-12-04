"""Mostra o que o extrator devolveu de uma remessa. LE SOMENTE.

Imprime, por documento:
  - tipo e confianca
  - os campos de valor exatamente como foram gravados
  - os estados gravados
  - as linhas do texto onde aparece "Valor" ou "Pago", que e onde o
    rotulo provavelmente foi capturado no lugar do numero

USO
    python ver_extracao.py
    python ver_extracao.py 18121605216946
"""

import sys
from pathlib import Path

import database as db
from document_classifier import classificar
from pdf_reader import extrair_por_tipo

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

REMESSA = sys.argv[1] if len(sys.argv) > 1 else "18121605216946"
CHAVES = (
    ("caminho_guia", "GUIA"),
    ("caminho_comp_jadlog", "COMP JADLOG"),
    ("caminho_comp_cliente", "COMP CLIENTE"),
)
CAMPOS = (
    "valor_guia",
    "valor_pago_jadlog",
    "valor_reembolso",
    "data_vencimento",
    "data_pagamento_jadlog",
    "data_reembolso",
    "numero_guia",
    "numero_nf",
    "cliente",
    "cnpj",
    "cnpj_pagador",
)

r = db.buscar_por_remessa(REMESSA)
if not r:
    raise SystemExit("remessa %s nao encontrada no banco" % REMESSA)

print("=" * 74)
print("REMESSA %s   status=%s" % (REMESSA, r.get("status")))
print("=" * 74)
print("banco   valor_guia            = %r" % (r.get("valor_guia"),))
print("banco   valor_pago_jadlog     = %r" % (r.get("valor_pago_jadlog"),))
print("banco   valor_reembolso_cliente = %r" % (r.get("valor_reembolso_cliente"),))
print("banco   motivo_incompleta     = %r" % (r.get("motivo_incompleta"),))

saida = []

for chave, rotulo in CHAVES:
    caminho = r.get(chave)
    print()
    print("=" * 74)
    print("%s  %s" % (rotulo, chave))
    print("=" * 74)
    if not caminho:
        print("  nao gravado no banco")
        continue
    p = Path(caminho)
    print("  arquivo: %s" % p.name)
    print("  existe : %s" % p.is_file())
    if not p.is_file():
        continue
    try:
        tipo, conf = classificar(p)
    except Exception as e:
        print("  classificar falhou: %s" % e)
        tipo, conf = "?", 0.0
    print("  tipo   : %s (confianca %.2f)" % (tipo, conf))
    try:
        dados = extrair_por_tipo(p, tipo)
    except Exception as e:
        print("  extrair falhou: %s" % e)
        continue
    print()
    print("  campos:")
    for k in CAMPOS:
        if k in dados:
            print("     %-24s %r" % (k, dados.get(k)))
    est = dados.get("estados") or {}
    if est:
        print()
        print("  estados:")
        for k, v in est.items():
            print("     %-24s %s" % (k, v))
    texto = dados.get("texto") or ""
    print()
    print("  texto extraido: %d caractere(s)" % len(texto))
    saida.append("### %s / %s (tipo %s)\n%s\n" % (rotulo, p.name, tipo, texto))

    print()
    print("  linhas com Valor / Pago / R$:")
    achou = 0
    for i, linha in enumerate(texto.splitlines(), 1):
        baixa = linha.lower()
        if "valor" in baixa or "pago" in baixa or "r$" in baixa:
            print("     %4d | %s" % (i, linha.strip()[:100]))
            achou += 1
            if achou >= 15:
                break
    if not achou:
        print("     nenhuma. O texto pode nao ter sido extraido (PDF digitalizado).")

arq = Path("texto_%s.txt" % REMESSA)
arq.write_text("\n".join(saida), encoding="utf-8")
print()
print("texto completo gravado em: %s" % arq)
