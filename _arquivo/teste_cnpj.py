from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
d = pr.extrair_por_tipo(p, "GUIA_FISCAL")

print("cnpj      :", d.get("cnpj"))
print("regra     :", (d.get("_rotulos") or {}).get("cnpj"))
print("estado    :", (d.get("estados") or {}).get("cnpj"))
print("confianca :", d.get("confianca"), "| completo:", d.get("completo"))
print()
print("valor_guia  :", d.get("valor_guia"))
print("numero_guia :", d.get("numero_guia"))
print("cliente     :", d.get("cliente"))
print("tributo     :", d.get("tributo"))
