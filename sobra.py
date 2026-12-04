import json
import pathlib

c = json.loads(pathlib.Path("cache_guias.json").read_text(encoding="utf-8"))
ORI, DES, ALVO = "18249200595902", "18249200606204", 25.27

a = c[ORI]["guias"]
b = c[DES]["guias"]
nums_b = {g["numero_guia"] for g in b if g["numero_guia"]}

print("ORIGEM", ORI)
for g in a:
    print(
        "  %-45s %8.2f  num %s" % (g["arq"][:45], g["valor"], g["numero_guia"] or "-")
    )
print("DESTINO", DES)
for g in b:
    print(
        "  %-45s %8.2f  num %s" % (g["arq"][:45], g["valor"], g["numero_guia"] or "-")
    )

print()
for s in [x for x in a if abs(x["valor"] - ALVO) > 0.02]:
    mesmo_num = bool(s["numero_guia"]) and s["numero_guia"] in nums_b
    mesmo_val = any(abs(g["valor"] - s["valor"]) <= 0.02 for g in b)
    veredito = "COPIA" if mesmo_num else ("CONFLITO" if mesmo_val else "AUSENTE")
    print("SOBRA  %s (%.2f) num %s" % (s["arq"], s["valor"], s["numero_guia"] or "-"))
    print("  numero_guia no destino :", mesmo_num)
    print("  mesmo valor no destino :", mesmo_val)
    print("  veredito               :", veredito)
