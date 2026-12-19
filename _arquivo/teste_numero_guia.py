from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
d = pr.extrair_por_tipo(p, "GUIA_FISCAL")

print("confianca:", d.get("confianca"), "| completo:", d.get("completo"))
print("regra    :", (d.get("_rotulos") or {}).get("numero_guia"))
print()
for k, v in d.items():
    if k in ("texto", "_rotulos", "estados"):
        continue
    print("  %-18s %s" % (k, v))

esperado = "00023496554"
lido = d.get("numero_guia")
print()
print("OK " if lido == esperado else "ERRO", "numero_guia =", repr(lido), "| esperado =", repr(esperado))
print("valor_guia preservado:", d.get("valor_guia") == 28.47)
print("cliente preservado   :", d.get("cliente"))
