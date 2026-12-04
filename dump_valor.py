import inspect
import pdf_reader as pr

for nome in ("ROTULOS_VALOR_CLIENTE", "ROTULOS_DATA_CLIENTE", "LINHAS_PROIBIDAS_VALOR"):
    print(f"\n### {nome}\n{repr(getattr(pr, nome, None))}")

for fn in ("_buscar_valor_por_rotulo", "_maior_valor_seguro", "_linha_proibida"):
    f = getattr(pr, fn, None)
    if f:
        print(f"\n### {fn} (linha {f.__code__.co_firstlineno})\n{inspect.getsource(f)}")
