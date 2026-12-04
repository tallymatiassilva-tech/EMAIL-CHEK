"""Mostra as funcoes que o patch de aprendizado vai alterar.

1. aplicar_correcoes, como esta hoje.
2. gravar_layout e a assinatura que espera.
3. Se o texto do documento esta disponivel no momento da correcao.
"""
import inspect

import layout_cache
import pipeline

for modulo, nome in (
    (pipeline, "aplicar_correcoes"),
    (layout_cache, "gravar_layout"),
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
