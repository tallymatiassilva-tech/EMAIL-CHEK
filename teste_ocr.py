import io
import fitz
import pytesseract
from PIL import Image

ALVO = "data/Reembolsos/18106900545290/Comprovante Jadlog.pdf"
with fitz.open(ALVO) as doc:
    pix = doc[0].get_pixmap(dpi=200)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    print(f"Imagem renderizada: {img.size[0]}x{img.size[1]} px")
    try:
        txt = pytesseract.image_to_string(img, lang="por")
        print(f"OCR OK: {len(txt)} caractere(s)")
        print(txt[:800])
    except Exception as e:
        print(f"OCR FALHOU: {type(e).__name__}: {e}")
