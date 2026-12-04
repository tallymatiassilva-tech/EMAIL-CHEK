"""Mostra o codigo exato onde o valor se perde.

1. conciliation_engine._carregar_documentos: confirma que a conciliacao
   reextrai o PDF do disco e ignora o valor ja gravado no banco.
2. pdf_reader._extrair_comprovante_cliente: onde "R$ 307.66" nao e aceito.

Somente leitura.
"""
import inspect
import conciliation_engine
import pdf_reader

ALVOS = (
    (conciliation_engine, "_carregar_documentos"),
    (pdf_reader, "_extrair_comprovante_cliente"),
)

for modulo, nome in ALVOS:
    fn = getattr(modulo, nome, None)
    print("=" * 78)
    print("%s.%s" % (modulo.__name__, nome))
    print("=" * 78)
    if fn is None:
        print("  NAO EXISTE neste modulo")
        print()
        continue
    try:
        print(inspect.getsource(fn))
    except Exception as e:
        print("  sem fonte:", e)
    print()

print("=" * 78)
print("CONFIRMACAO DO FLUXO")
print("=" * 78)
import pipeline
print("  pipeline tem _resgatar_campos :",
      hasattr(pipeline, "_resgatar_campos"))
print("  conciliation_engine usa       :",
      "reextrai via extrair_por_tipo"
      if "extrair_por_tipo" in inspect.getsource(
          conciliation_engine._carregar_documentos)
      else "outro caminho")
