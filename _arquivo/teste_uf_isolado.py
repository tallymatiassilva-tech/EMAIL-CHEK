from pathlib import Path
from ocr_engine import extrair_texto
import uf_dare

p = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO1.pdf")
texto = extrair_texto(p)
log = {}
print("uf    :", uf_dare.uf_por_nome_estado(texto, log))
print("regra :", log.get("uf"))
