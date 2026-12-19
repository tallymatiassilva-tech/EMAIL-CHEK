import inspect
import pdf_reader as pr

print("CONSTANTES DE ESTADO:")
for n in sorted(dir(pr)):
    if n.startswith("CAMPO_") or "BAIXA" in n.upper():
        print("  %s = %r" % (n, getattr(pr, n)))

for nome in ("_montar_estados", "_primeiro_cnpj"):
    f = getattr(pr, nome, None)
    if f is None:
        print("\n### %s NAO EXISTE" % nome)
        continue
    print("\n### %s (linha %d)" % (nome, f.__code__.co_firstlineno))
    print(inspect.getsource(f))
