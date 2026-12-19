import re
from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
d = pr.extrair_por_tipo(p, "GUIA_FISCAL")
texto = d.get("texto") or ""

print("ROTULOS_NUMERO_GUIA =", repr(getattr(pr, "ROTULOS_NUMERO_GUIA", None)))
print("\nlinhas com 'guia' ou 'documento':\n")
for i, l in enumerate(texto.splitlines()):
    if re.search(r"(?i)guia|documento|nosso\s*numero|autentic", l):
        print(f"  {i:3} | {l}")

print("\nsequencias longas de digitos:\n")
for i, l in enumerate(texto.splitlines()):
    for m in re.finditer(r"\b\d{10,}\b", l):
        print(f"  {i:3} | {m.group(0)}  <- {l[:70]}")
