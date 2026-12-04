from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO2.pdf")
d = pr.extrair_por_tipo(p, "COMPROVANTE_JADLOG")

nn = d.get("nosso_numero")
print("nosso_numero:", repr(nn))
print("regra       :", (d.get("_rotulos") or {}).get("nosso_numero"))
print("estado      :", (d.get("estados") or {}).get("nosso_numero"))
print("confianca   :", d.get("confianca"), "| completo:", d.get("completo"))
print()
for k in ("valor_pago_jadlog", "data_pagamento_jadlog",
          "cnpj_pagador", "nome_pagador", "autenticacao"):
    print("  %-22s %s" % (k, d.get(k)))

print()
esperado = "85610000000284701192026080500999000023496554"
print("OK " if nn == esperado else "ERRO", "valor esperado da linha 15")
if nn:
    print("digitos     :", len(nn))
    print("ultimos 11  :", nn[-11:], "== numero_guia?", nn[-11:] == "00023496554")
print("5 campos antigos intactos:", d.get("valor_pago_jadlog") == 28.47 and d.get("autenticacao") == "728E9DA9E0BA5CB9")
