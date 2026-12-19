"""Separa quem e de quem na pasta 18249200615464.

O QUE A LEITURA MOSTROU
    A pasta tem documentos de DOIS contribuintes:
      FRANCIELE PINTO DOS SANTOS 1.pdf -> DARE cnpj 04200198000108 (MARLON) R$ 32,92
      FRANCIELE PINTO DOS SANTOS1.pdf  -> DARE cnpj 28925853000153 (FRANCIELE) R$ 75,56
      FRANCIELE PINTO DOS SANTOS2.pdf  -> comprovante PADRAO R$ 75,56
      jadlog81826112026 (1).pdf        -> transferencia R$ 760,02

    Os R$ 75,56 nao sao 32,92 + 42,64: sao a guia da propria Franciele.
    A DIVERGENCIA_VALOR (32,92 x 75,56) e contaminacao de pasta.

    Este script responde:
    1. A Franciele tem remessa no banco? Se sim, os documentos dela
       deveriam estar na pasta dela.
    2. Cada PDF: tipo, CNPJ e valor.
    3. O que sobra se ficar apenas o que e do Marlon.
    4. O que o pipeline gravaria hoje, com o leitor ja corrigido.

Somente leitura.
"""
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc
from document_classifier import classificar

REMESSA = "18249200615464"
CNPJ_MARLON = "04200198000108"
CNPJ_FRANCIELE = "28925853000153"


def dig(c):
    return "".join(ch for ch in str(c or "") if ch.isdigit())


print("=" * 70)
print("1. A FRANCIELE TEM REMESSA NO BANCO?")
print("=" * 70)
with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, status, cliente, cnpj_cliente, cnpj_guia, "
        "valor_guia, valor_pago_jadlog FROM reembolsos")
    todas = cur.fetchall()
dela = [r for r in todas
        if CNPJ_FRANCIELE in (dig(r["cnpj_cliente"]), dig(r["cnpj_guia"]))]
print("  remessas com cnpj %s: %d" % (CNPJ_FRANCIELE, len(dela)))
for r in dela[:8]:
    print("    %-16s %-22s guia %s | pago %s"
          % (r["numero_remessa"], r["status"],
             r["valor_guia"], r["valor_pago_jadlog"]))
if not dela:
    print("  nenhuma. Se os documentos dela estao aqui, a remessa dela")
    print("  nunca foi importada - ou os documentos foram trocados.")

print()
print("=" * 70)
print("2. CADA PDF DA PASTA")
print("=" * 70)
pasta = Path(PASTA_ANEXOS_PADRAO) / REMESSA
documentos = []
for f in sorted(pasta.iterdir()):
    if not f.is_file() or f.suffix.lower() != ".pdf":
        continue
    tipo, score = classificar(f)
    cnpj = valor = None
    if tipo == TipoDoc.GUIA:
        d = pdf_reader.extrair_por_tipo(f, TipoDoc.GUIA)
        cnpj = dig(d.get("cnpj"))
        valor = d.get("valor_guia")
    elif tipo in (TipoDoc.COMP_CLIENTE, TipoDoc.COMP_JADLOG):
        d = pdf_reader.extrair_por_tipo(f, tipo)
        valor = (d.get("valor_reembolso") or d.get("valor_pago_jadlog"))
    dono = ("MARLON" if cnpj == CNPJ_MARLON else
            "FRANCIELE" if cnpj == CNPJ_FRANCIELE else
            "?" if not cnpj else "cnpj " + cnpj)
    print("  %-38s %-24s %-10s %s"
          % (f.name[:38], tipo, dono, ("R$ %.2f" % float(valor)) if valor else "-"))
    documentos.append({"arquivo": f.name, "tipo": tipo, "cnpj": cnpj,
                       "valor": valor, "dono": dono})

print()
print("=" * 70)
print("3. O QUE SOBRA SO PARA O MARLON")
print("=" * 70)
do_marlon = [d for d in documentos if d["dono"] == "MARLON"]
da_franciele = [d for d in documentos if d["dono"] == "FRANCIELE"]
print("  do Marlon     : %d -> %s"
      % (len(do_marlon), [d["arquivo"][:30] for d in do_marlon]))
print("  da Franciele  : %d -> %s"
      % (len(da_franciele), [d["arquivo"][:30] for d in da_franciele]))
guias_marlon = [d for d in do_marlon if d["tipo"] == TipoDoc.GUIA]
soma_marlon = round(sum(float(d["valor"] or 0) for d in guias_marlon), 2)
print("  guia(s) do Marlon: %d | soma R$ %.2f" % (len(guias_marlon), soma_marlon))
print("  planilha declara : R$ 32.92")
print("  bate?            :", abs(soma_marlon - 32.92) < 0.01)

print()
print("=" * 70)
print("4. O QUE O PIPELINE GRAVARIA HOJE")
print("=" * 70)
print("  Com o leitor corrigido, a transferencia de 760,02 e reconhecida")
print("  como comprovante do cliente. Rodar processar_remessa() nesta")
print("  pasta gravaria:")
print("    valor_guia              = 32.92  (guia do Marlon)")
comp = [d for d in documentos
        if d["tipo"] == TipoDoc.COMP_CLIENTE and d["valor"]]
if comp:
    print("    valor_reembolso_cliente = %.2f  <- pagamento do LOTE inteiro"
          % max(float(d["valor"]) for d in comp))
    print("    -> 760,02 contra guia de 32,92: divergencia falsa, e a mesma")
    print("       para as 30 remessas do lote.")
print()
print("  Esta e a razao de o lote existir: o comprovante de 760,02 nao")
print("  pertence a uma remessa, pertence a 30.")
