from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
d = pr.extrair_por_tipo(p, "GUIA_FISCAL")
print("uf    :", d.get("uf"))
print("regra :", (d.get("_rotulos") or {}).get("uf"))
print("guia  :", d.get("numero_guia"), "| valor:", d.get("valor_guia"))
