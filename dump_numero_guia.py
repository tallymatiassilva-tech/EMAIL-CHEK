import inspect
import re
import pdf_reader as pr

print("FUNCOES COM 'guia' NO NOME:\n")
for n in sorted(dir(pr)):
    if "guia" in n.lower():
        obj = getattr(pr, n)
        if callable(obj) and getattr(obj, "__module__", "") == "pdf_reader":
            print(f"### {n} (linha {obj.__code__.co_firstlineno})")
            try:
                print(inspect.getsource(obj))
            except OSError:
                print("   (fonte indisponivel)")
            print()

print("\nOND E numero_guia APARECE:\n")
src = open("pdf_reader.py", encoding="utf-8").read().split("\n")
for i, l in enumerate(src, 1):
    if "numero_guia" in l or "NUMERO_GUIA" in l.upper():
        print(f"  {i:5} | {l}")

print("\nCOMO O BLOCO DE VALORES ALINHA (funcao auxiliar):\n")
f = getattr(pr, "_valor_por_bloco", None)
if f:
    print(f"### _valor_por_bloco (linha {f.__code__.co_firstlineno})")
    print(inspect.getsource(f))
