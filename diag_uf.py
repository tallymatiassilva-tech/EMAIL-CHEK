from pathlib import Path
import pdf_reader as pr
from ocr_engine import extrair_texto

print("=== 1. patch instalado? ===")
print("_uf_por_nome_estado :", hasattr(pr, "_uf_por_nome_estado"))
print("_UF_POR_ESTADO      :", hasattr(pr, "_UF_POR_ESTADO"))
print("_sem_acento         :", hasattr(pr, "_sem_acento"))
src = Path("pdf_reader.py").read_text(encoding="utf-8")
print("chamada no codigo   :", "_uf_por_nome_estado(texto" in src)
print("backup do patch     :", Path("pdf_reader_antes_uf.py.bak").exists())

print()
print("=== 2. primeiras 15 linhas do texto ===")
p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
bruto = extrair_texto(p)
texto = pr._normalizar_texto(bruto) if hasattr(pr, "_normalizar_texto") else bruto
for i, l in enumerate(texto.splitlines()[:15]):
    print("%2d | %s" % (i, l))

print()
print("=== 3. helper direto ===")
if hasattr(pr, "_uf_por_nome_estado"):
    log = {}
    print("resultado:", pr._uf_por_nome_estado(texto, log))
    print("log:", log)
else:
    print("(helper nao existe: o patch nao rodou ou abortou)")

print()
print("=== 4. codigo em volta ===")
linhas = src.split("\n")
for i, l in enumerate(linhas):
    if 'campos["uf"]' in l or "_uf_por_nome_estado(texto" in l:
        for j in range(max(0, i - 2), min(len(linhas), i + 3)):
            print("%4d | %s" % (j + 1, linhas[j]))
        print("  ---")
