"""Diagnostica a extracao do comprovante Pix do Mercado Pago.

RESPONDE TRES COISAS
  1. o que o Tesseract leu, linha por linha
  2. se pre-processar a imagem faz o valor sair certo (13,42)
  3. quais padroes do pdf_reader tratam data e valor hoje

SOMENTE LEITURA. Nao altera arquivo nem banco.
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

if not ALVO.is_file():
    sys.exit("arquivo nao encontrado: %s" % ALVO)


def linha(c="-", n=72):
    print(c * n)


print()
linha("=")
print("1. TEXTO DO OCR (como o app ve hoje)")
linha("=")
texto = ""
try:
    from ocr_engine import extrair_texto
    texto = extrair_texto(ALVO) or ""
except Exception:
    try:
        import pytesseract
        from PIL import Image
        with Image.open(ALVO) as im:
            texto = pytesseract.image_to_string(im, lang="por")
    except Exception as e:
        print("  OCR indisponivel: %s" % e)

for i, l in enumerate([x for x in texto.splitlines() if x.strip()], 1):
    print("  %2d | %s" % (i, l.strip()[:68]))

print()
print("  caracteres: %d" % len(texto))

print()
linha("=")
print("2. O QUE O PARSER ATUAL CONSEGUE TIRAR DESSE TEXTO")
linha("=")

TESTES = {
    "data dd/mm/aaaa": r"(\d{2}/\d{2}/\d{4})",
    "data mes extenso": r"(\d{2}/[a-zA-ZçÇ]{3,}/\d{4})",
    "valor com virgula": r"R\$\s*([\d.]+,\d{2})",
    "valor qualquer": r"R\$\s*([\d.,]+)",
    "cnpj formatado": r"(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})",
    "id transacao pix": r"ID de transa[^\n]*\n\s*([A-Z0-9]{20,})",
    "nome origem": r"Origem e destino\s*\n\s*([^\n]+)",
}
for rot, pad in TESTES.items():
    m = re.search(pad, texto, re.I | re.M)
    print("  %-20s %s" % (rot, repr(m.group(1))[:44] if m else "NAO ACHOU"))

print()
linha("=")
print("3. TESTE DE PRE-PROCESSAMENTO (o valor sai certo?)")
linha("=")
try:
    import pytesseract
    from PIL import Image, ImageOps, ImageFilter

    with Image.open(ALVO) as base:
        base = base.convert("L")

        variantes = []
        for fator in (2, 3):
            grande = base.resize(
                (base.width * fator, base.height * fator), Image.LANCZOS)
            variantes.append(("cinza %dx" % fator, grande))
            auto = ImageOps.autocontrast(grande)
            variantes.append(("autocontraste %dx" % fator, auto))
            nitido = auto.filter(ImageFilter.SHARPEN)
            variantes.append(("sharpen %dx" % fator, nitido))

        for rot, img in variantes:
            for psm in (6, 4):
                try:
                    t = pytesseract.image_to_string(
                        img, lang="por", config="--psm %d" % psm)
                except Exception:
                    continue
                m = re.search(r"R\$\s*([\d.,]+)", t)
                achado = m.group(1) if m else "---"
                ok = "OK" if achado.replace(".", "").replace(",", "") == "1342" else ""
                if m or psm == 6:
                    print("  %-18s psm %d -> R$ %-8s %s" % (rot, psm, achado, ok))
except Exception as e:
    print("  teste indisponivel: %s: %s" % (type(e).__name__, e))

print()
linha("=")
print("4. PADROES DE DATA E VALOR NO pdf_reader.py")
linha("=")
p = Path("pdf_reader.py")
if not p.is_file():
    print("  pdf_reader.py nao encontrado")
else:
    txt = p.read_text(encoding="utf-8-sig")
    linhas = txt.splitlines()
    print("  %d linhas" % len(linhas))
    print()
    alvos = []
    for i, l in enumerate(linhas, 1):
        if re.search(r"%d/%m/%Y|%Y-%m-%d|strptime|date_reembolso|data_reembolso"
                     r"|valor_reembolso|reais|_parse_valor|_parse_data", l):
            alvos.append((i, l.rstrip()))
    print("  ocorrencias: %d" % len(alvos))
    for i, l in alvos[:40]:
        print("  %4d | %s" % (i, l.strip()[:80]))
    if len(alvos) > 40:
        print("  ... e mais %d" % (len(alvos) - 40))

print()
linha("=")
print("5. MODULOS DE APOIO")
linha("=")
for nome in ("valor_tolerante.py", "patch_data_extenso.py",
             "patch_data_extenso_v2.py", "ocr_engine.py"):
    f = Path(nome)
    if not f.is_file():
        print("  %-24s ausente" % nome)
        continue
    t = f.read_text(encoding="utf-8-sig")
    marcas = []
    if "agosto" in t or "meses" in t.lower() or "MESES" in t:
        marcas.append("trata mes por extenso")
    if "1342" in t or "sem_virgula" in t:
        marcas.append("trata valor sem virgula")
    print("  %-24s %d linhas%s" % (nome, len(t.splitlines()),
                                   "  [" + ", ".join(marcas) + "]" if marcas else ""))
    for da in ("def parse_data", "def parse_valor", "def normalizar", "def extrair_texto"):
        if da in t:
            print("       tem %s" % da.replace("def ", ""))

print()
print("fim. nada foi alterado.")
