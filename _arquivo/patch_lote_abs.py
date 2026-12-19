import ast, shutil, sys
from datetime import datetime
from pathlib import Path

ALVO = Path("vincular_lote.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: vincular_lote.py nao esta nesta pasta.")

raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

if "absoluto: SaveAsFile" in src:
    sys.exit("ABORTADO: a correcao ja esta aplicada.")

A1 = 'PASTA_TEMP = Path("_vinculo_temp_lote")'
if src.count(A1) != 1:
    sys.exit("ABORTADO: nao achei PASTA_TEMP.")
src = src.replace(
    A1, 'PASTA_TEMP = Path("_vinculo_temp_lote").resolve()  # absoluto: SaveAsFile', 1
)

A2 = 'ARQ_RELATORIO = Path("_vinculo_lote.csv")'
if src.count(A2) != 1:
    sys.exit("ABORTADO: nao achei ARQ_RELATORIO.")
src = src.replace(A2, A2 + "\nFALHAS_SALVAR = []", 1)

A3 = '            print("      falha ao salvar %s: %s" % (nome, e))'
if src.count(A3) != 1:
    sys.exit("ABORTADO: nao achei o handler de falha ao salvar.")
src = src.replace(
    A3,
    A3 + '\n            FALHAS_SALVAR.append("%s: %s" % (nome, str(e)[:80]))',
    1,
)

A4 = "    destino = Path(destino_raiz) / numero"
if src.count(A4) != 1:
    sys.exit("ABORTADO: nao achei destino em vincular().")
src = src.replace(A4, "    destino = (Path(destino_raiz) / numero).resolve()", 1)

A5 = '    print("  relatorio :", ARQ_RELATORIO.name)'
if src.count(A5) != 1:
    sys.exit("ABORTADO: nao achei o resumo final.")
AVISO = '''    if FALHAS_SALVAR:
        print()
        print("  ATENCAO: %d anexo(s) nao puderam ser salvos" % len(FALHAS_SALVAR))
        for f in FALHAS_SALVAR[:5]:
            print("     ", f)
        print("  anexo nao salvo nao e classificado: o resumo acima subestima.")
'''
src = src.replace(A5, AVISO + A5, 1)

ast.parse(src)

bak = Path("vincular_lote_antes_abs_%s.py" % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(ALVO, bak)
ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("PATCH APLICADO em vincular_lote.py")
print("backup:", bak.name)
