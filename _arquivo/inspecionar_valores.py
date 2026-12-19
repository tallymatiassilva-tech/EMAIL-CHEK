import re
from ocr_engine import extrair_texto

t = extrair_texto(r"data\Reembolsos\18106900545290\Comprovante Jadlog.pdf")
for i, l in enumerate(t.splitlines()):
    if re.search(r"\d+[.,]\d{2}", l):
        print(f"{i:3} | {l}")
