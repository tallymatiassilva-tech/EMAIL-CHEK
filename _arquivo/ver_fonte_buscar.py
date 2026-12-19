"""Mostra o que o patch de leitura precisa conhecer."""
import inspect
import layout_cache
import pdf_reader

for modulo, nome in (
    (layout_cache, "buscar_layout"),
    (layout_cache, "calcular_hash"),
    (pdf_reader, "extrair_por_tipo"),
):
    print("=" * 78)
    print("%s.%s" % (modulo.__name__, nome))
    print("=" * 78)
    fn = getattr(modulo, nome, None)
    if fn is None:
        print("  NAO EXISTE")
        print()
        continue
    try:
        print(inspect.getsource(fn))
    except Exception as e:
        print("  sem fonte:", e)
    print()
