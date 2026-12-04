"""Quem realmente esta na pasta 18249200615464, e onde foram parar os documentos.

POR QUE
    O cliente diz que a remessa nao e dele. Os nomes dos arquivos
    confirmam que sao de FRANCIELE. Mas a aritmetica diz que o pagamento
    de R$ 760,02 inclui os R$ 32,92 dessa remessa, e o CNPJ no banco e o
    do MARLON. Duas leituras possiveis:

      A. A remessa nao e dele -> R$ 32,92 pagos a mais, vira credito
      B. A remessa e dele, mas os PDFs foram coletados na pasta errada
         -> nao ha valor sobrando, o erro e so documental

    Este script le os PDFs da pasta e procura a troca.

Somente leitura.
"""
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

REMESSA = "18249200615464"
CNPJ_MARLON = "04200198000108"
NOME = "FRANCIELE"


def limpar(cnpj):
    return "".join(c for c in str(cnpj or "") if c.isdigit())


print("=" * 70)
print("1. O QUE OS PDFs DA PASTA DIZEM")
print("=" * 70)
pasta = Path(PASTA_ANEXOS_PADRAO) / REMESSA
if not pasta.is_dir():
    print("  pasta nao encontrada:", pasta)
else:
    for f in sorted(pasta.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".pdf":
            continue
        print()
        print("  %s  (%.1f KB)" % (f.name, f.stat().st_size / 1024))
        for tipo in (TipoDoc.GUIA, TipoDoc.COMP_JADLOG, TipoDoc.COMP_CLIENTE):
            try:
                d = pdf_reader.extrair_por_tipo(f, tipo)
            except Exception as e:
                print("     %-22s erro: %s" % (tipo, e))
                continue
            if d.get("confianca") == 0 and not d.get("texto"):
                continue
            print("     tentativa %s" % tipo)
            for k in ("cnpj", "cnpj_pagador", "cliente", "tomador",
                      "valor_guia", "valor_pago_jadlog", "valor_reembolso",
                      "data_vencimento", "data_pagamento_jadlog",
                      "data_reembolso", "nome_pagador", "autenticacao"):
                v = d.get(k)
                if v:
                    print("       %-22s %r" % (k, v))
            print("       %-22s %d%%" % ("confianca", d.get("confianca") or 0))
            if d.get("confianca"):
                break

print()
print("=" * 70)
print("2. QUEM TEM GUIA DE R$ 42,64 OU PAGO DE R$ 75,56")
print("=" * 70)
print("  hipotese: 32,92 + 42,64 = 75,56 (duas guias num comprovante)")
with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, status, cnpj_cliente, valor_guia, "
        "valor_pago_jadlog FROM reembolsos "
        "WHERE ABS(COALESCE(valor_guia,0) - 42.64) < 0.02 "
        "   OR ABS(COALESCE(valor_pago_jadlog,0) - 75.56) < 0.02")
    linhas = cur.fetchall()
if not linhas:
    print("  nenhuma remessa com esses valores")
for r in linhas:
    print("    %-16s %-22s cnpj %s | guia %s | pago %s"
          % (r["numero_remessa"], r["status"], limpar(r["cnpj_cliente"]) or "-",
             r["valor_guia"], r["valor_pago_jadlog"]))

print()
print("=" * 70)
print("3. PASTAS COM DOCUMENTOS DA %s" % NOME)
print("=" * 70)
achadas = []
for p in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
    if not p.is_dir():
        continue
    try:
        nomes = [f.name.upper() for f in p.iterdir() if f.is_file()]
    except OSError:
        continue
    if any(NOME in n for n in nomes):
        achadas.append(p)

print("  %d pasta(s)" % len(achadas))
for p in achadas:
    reg = db.buscar_por_remessa(p.name) or {}
    print()
    print("    %s" % p.name)
    print("      banco   : %s | cnpj %s"
          % (reg.get("status") or "NAO EXISTE",
             limpar(reg.get("cnpj_cliente")) or "-"))
    print("      valor   : guia %s | pago %s"
          % (reg.get("valor_guia"), reg.get("valor_pago_jadlog")))
    docs = [f.name for f in p.iterdir()
            if f.is_file() and f.suffix.lower() == ".pdf"]
    print("      pdfs    : %s" % docs[:4])
    for f in sorted(x for x in p.iterdir()
                    if x.is_file() and x.suffix.lower() == ".pdf"):
        try:
            d = pdf_reader.extrair_por_tipo(f, TipoDoc.GUIA)
        except Exception:
            continue
        c = limpar(d.get("cnpj"))
        if c:
            marca = " <-- CNPJ DO MARLON" if c == CNPJ_MARLON else ""
            print("      %s -> cnpj %s%s" % (f.name[:34], c, marca))
            break

print()
print("=" * 70)
print("4. RESUMO")
print("=" * 70)
print("  Se os PDFs da %s mostram CNPJ diferente do Marlon e alguma" % REMESSA)
print("  pasta da %s mostra o CNPJ %s, houve troca de" % (NOME, CNPJ_MARLON))
print("  pastas: a remessa e do Marlon e o erro e documental.")
print()
print("  Se nenhuma pasta tem o CNPJ do Marlon e o valor 32,92 aparece")
print("  pago no comprovante, o cliente pagou a mais e os R$ 32,92")
print("  precisam de decisao comercial.")
