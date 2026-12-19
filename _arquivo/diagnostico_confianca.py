import inspect
from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
d = pr.extrair_por_tipo(p, "GUIA_FISCAL")

print("estados:")
for c in sorted(d.get("estados") or {}):
    print("  %-18s %s" % (c, d["estados"][c]))
print("\nconfianca:", d.get("confianca"), "| completo:", d.get("completo"))

for n in sorted(dir(pr)):
    if "confian" in n.lower() or "complet" in n.lower():
        o = getattr(pr, n)
        if callable(o) and getattr(o, "__module__", "") == "pdf_reader":
            print("\n### %s (linha %d)" % (n, o.__code__.co_firstlineno))
            try:
                print(inspect.getsource(o))
            except OSError:
                print("   (fonte indisponivel)")

print("\nlinhas com confianca/completo:")
for i, l in enumerate(open("pdf_reader.py", encoding="utf-8").read().split("\n"), 1):
    if "confianca" in l.lower() or "completo" in l.lower():
        print("  %5d | %s" % (i, l))
