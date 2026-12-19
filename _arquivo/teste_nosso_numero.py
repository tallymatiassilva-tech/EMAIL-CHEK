from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO2.pdf")
d = pr.extrair_por_tipo(p, "COMPROVANTE_JADLOG")

print("nosso_numero:", repr(d.get("nosso_numero")))
print("regra       :", (d.get("_rotulos") or {}).get("nosso_numero"))
print("estado      :", (d.get("estados") or {}).get("nosso_numero"))
print("confianca   :", d.get("confianca"), "| completo:", d.get("completo"))
print()
for k in ("valor_pago_jadlog", "data_pagamento_jadlog",
          "cnpj_pagador", "nome_pagador", "autenticacao"):
    print("  %-22s %s" % (k, d.get(k)))

ok = bool(d.get("nosso_numero"))
print()
print("OK " if ok else "ERRO", "nosso_numero lido" if ok else "nosso_numero continua vazio")
print("confianca e os 5 campos antigos continuam iguais?" )
