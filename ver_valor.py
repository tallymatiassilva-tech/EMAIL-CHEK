"""Testa se o valor sai 13,42 lendo so a faixa ampliada.

Usa config.TESSERACT_CMD, entao nao depende do PATH. E a pergunta que
falta: o valor desta captura e recuperavel por OCR?

SOMENTE LEITURA.
"""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ALVO = Path(sys.argv[1]) if len(sys.argv) > 1 \
    else Path.home() / "Downloads" / "2903f336d5547b1d0ec6d322b080d0ba.jpg"

CMD = None
try:
    import config
    CMD = getattr(config, "TESSERACT_CMD", None)
except Exception as e:
    print("config: %s" % e)

print()
print("=" * 72)
print("1. MOTOR")
print("=" * 72)
print("  config.TESSERACT_CMD : %r" % CMD)
if not CMD or not Path(CMD).is_file():
    sys.exit("  caminho ausente ou invalido. Rode config_tesseract.py antes.")

import pytesseract
pytesseract.pytesseract.tesseract_cmd = CMD

print("  versao               : %s" % pytesseract.get_tesseract_version())
langs = pytesseract.get_languages(config="")
print("  idiomas              : %s" % ", ".join(langs))
LANG = "por" if "por" in langs else ("eng" if "eng" in langs else langs[0])
print("  usado                : %r%s" % (LANG, "" if LANG == "por"
      else "   <-- 'por' ausente: acentos e virgula saem errados"))

if not ALVO.is_file():
    sys.exit("  imagem nao encontrada: %s" % ALVO)

from PIL import Image, ImageOps

print()
print("=" * 72)
print("2. FAIXA DO VALOR")
print("=" * 72)

with Image.open(ALVO) as im:
    base = im.convert("L")
    W, H = base.size
print("  imagem: %dx%d" % (W, H))
print()

achados = []
for j0, j1 in ((0.14, 0.24), (0.17, 0.29), (0.10, 0.34)):
    rec = base.crop((0, int(H * j0), W, int(H * j1)))
    rec = ImageOps.autocontrast(rec)
    for esc in (3, 4):
        img = rec.resize((rec.width * esc, rec.height * esc), Image.LANCZOS)
        for psm in (7, 6, 11):
            try:
                t = pytesseract.image_to_string(
                    img, lang=LANG, config="--psm %d" % psm)
            except Exception as e:
                print("  %.2f-%.2f x%d psm%-2d ERRO %s"
                      % (j0, j1, esc, psm, type(e).__name__))
                continue
            limpo = " ".join(t.split())
            m = re.search(r"R\$\s*([\d.,º?°oO]{2,12})", limpo)
            bruto = m.group(1) if m else ""
            print("  %.2f-%.2f x%d psm%-2d -> %-13r %s"
                  % (j0, j1, esc, psm, bruto[:13], limpo[:42]))
            if bruto:
                achados.append(bruto)

print()
print("=" * 72)
print("3. VEREDITO")
print("=" * 72)
if not achados:
    print("  nenhuma faixa devolveu valor")
    print("  -> valor NAO recuperavel por OCR nesta captura")
else:
    print("  valores lidos: %s" % sorted(set(achados)))
    bons = [a for a in achados
            if re.sub(r"\D", "", a) in ("1342", "134200", "1342,00")]
    if bons:
        print("  candidatos a 13,42: %d" % len(bons))
        print("  -> RECUPERAVEL (%r): da para corrigir no codigo" % bons[0])
    else:
        print("  -> NAO recuperavel: manter NAO_LIDO e corrigir na tela")
print()
print("fim. nada foi alterado.")
