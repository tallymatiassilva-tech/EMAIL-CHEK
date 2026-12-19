"""Descobre como o ocr_engine acha o Tesseract e testa o valor.

POR QUE A SECAO 3 ANTERIOR SAIU VAZIA
  pytesseract procura tesseract.exe no PATH do Windows e nao acha.
  Mas o app funciona: o log mostra "OCR concluido: 536 chars". Logo o
  ocr_engine.py aponta o executavel por outro caminho (tesseract_cmd,
  variavel de ambiente ou pasta do projeto).

Este script:
  1. le do proprio ocr_engine como o Tesseract e localizado
  2. configura pytesseract com esse caminho
  3. detecta os idiomas realmente instalados
  4. testa a faixa do valor ampliada, com o idioma que funciona
  5. imprime _data_extenso e os helpers de valor do pdf_reader

SOMENTE LEITURA. Nada e alterado.
"""
import ast
import os
import re
import shutil
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def linha(c="-", n=72):
    print(c * n)


# ================================================================ 1
print()
linha("=")
print("1. COMO O ocr_engine LOCALIZA O TESSERACT")
linha("=")

caminho_cfg = None
idioma_cfg = None

p = Path("ocr_engine.py")
if p.is_file():
    txt = p.read_text(encoding="utf-8-sig")
    lns = txt.splitlines()
    print("  ocr_engine.py: %d linhas" % len(lns))
    print()
    for i, l in enumerate(lns, 1):
        if re.search(r"tesseract_cmd|TESSERACT|tesseract\.exe|which\(|shutil"
                     r"|PROGRAMFILES|LOCALAPPDATA|lang\s*=|LANG", l, re.I):
            print("  %4d | %s" % (i, l.strip()[:82]))
            m = re.search(r'["\']([A-Za-z]:\\[^"\']*tesseract[^"\']*)["\']', l, re.I)
            if m and not caminho_cfg:
                caminho_cfg = m.group(1)
            m = re.search(r'lang\s*=\s*["\']([a-z+]+)["\']', l)
            if m and not idioma_cfg:
                idioma_cfg = m.group(1)
else:
    print("  ocr_engine.py nao encontrado")

# candidatos, caso o ocr_engine monte o caminho dinamicamente
CANDIDATOS = [
    caminho_cfg,
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe"),
    str(Path.cwd() / "Tesseract-OCR" / "tesseract.exe"),
    str(Path.cwd() / "tesseract" / "tesseract.exe"),
    shutil.which("tesseract"),
]

print()
print("  candidatos testados:")
achado = None
for c in CANDIDATOS:
    if not c:
        continue
    ok = Path(c).is_file()
    print("     %-62s %s" % (c[:62], "SIM" if ok else "nao"))
    if ok and not achado:
        achado = c

if not achado:
    sys.exit("\n  Nenhum tesseract.exe encontrado. Nada mais a testar.")

print()
print("  USANDO: %s" % achado)
print("  idioma no codigo: %r" % idioma_cfg)

# ================================================================ 2
print()
linha("=")
print("2. IDIOMAS INSTALADOS")
linha("=")
import pytesseract
pytesseract.pytesseract.tesseract_cmd = achado

try:
    print("  versao : %s" % pytesseract.get_tesseract_version())
    langs = pytesseract.get_languages(config="")
    print("  idiomas: %s" % ", ".join(langs))
except Exception as e:
    sys.exit("  falhou: %s" % e)

ORDEM = [idioma_cfg, "por", "eng"]
LANG = next((x for x in ORDEM if x and x in langs), None)
if LANG is None:
    LANG = langs[0] if langs else None
print("  usado  : %r%s" % (LANG, "" if LANG == "por"
                           else "   <-- 'por' ausente explica a secao 3 vazia"))

# ================================================================ 3
print()
linha("=")
print("3. VALOR NA FAIXA AMPLIADA")
linha("=")
from PIL import Image, ImageOps

ALVO = Path(sys.argv[1]) if len(sys.argv) > 1 \
    else Path.home() / "Downloads" / "2903f336d5547b1d0ec6d322b080d0ba.jpg"
if not ALVO.is_file():
    sys.exit("  arquivo nao encontrado: %s" % ALVO)

with Image.open(ALVO) as im:
    base = im.convert("L")
    W, H = base.size
print("  imagem: %dx%d" % (W, H))
print()

achados = []
for j0, j1 in ((0.14, 0.24), (0.17, 0.29), (0.10, 0.34)):
    recorte = base.crop((0, int(H * j0), W, int(H * j1)))
    recorte = ImageOps.autocontrast(recorte)
    for esc in (3, 4):
        img = recorte.resize((recorte.width * esc, recorte.height * esc),
                             Image.LANCZOS)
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
                  % (j0, j1, esc, psm, bruto[:13], limpo[:44]))
            if bruto:
                achados.append(bruto)

print()
if not achados:
    print("  nenhuma faixa devolveu valor")
else:
    print("  valores lidos: %s" % sorted(set(achados)))
    bons = [a for a in achados if re.sub(r"\D", "", a) in ("1342", "134200")]
    print("  candidatos a 13,42: %d" % len(bons))
    if bons:
        print("  -> RECUPERAVEL: %r" % bons[0])
    else:
        print("  -> NAO recuperavel por OCR nesta captura")

# ================================================================ 4
print()
linha("=")
print("4. _data_extenso NO pdf_reader")
linha("=")

p = Path("pdf_reader.py")
if not p.is_file():
    sys.exit("  pdf_reader.py nao encontrado")

txt = p.read_text(encoding="utf-8-sig")
arv = ast.parse(txt)


def mostra(nome, limite=46):
    for n in ast.walk(arv):
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            seg = ast.get_source_segment(txt, n) or ""
            ls = seg.splitlines()
            print()
            print("  linhas %d-%d" % (n.lineno, n.end_lineno))
            for l in ls[:limite]:
                print("  | " + l)
            if len(ls) > limite:
                print("  | ... (%d linhas a mais)" % (len(ls) - limite))
            return
    print()
    print("  %s: NAO ENCONTRADA" % nome)


mostra("_data_extenso")

print()
linha("-")
print("  HELPERS DE VALOR")
linha("-")
for nome in ("_valor_ponto_unico", "_maior_valor_seguro"):
    mostra(nome, 30)

print()
linha("-")
print("  O QUE JA EXISTE")
linha("-")
for sinal, desc in (
    ("MESES", "mapa de meses por extenso"),
    ("agosto", "mes escrito no codigo"),
    ("locale", "uso de locale do sistema"),
    ("setlocale", "setlocale chamado"),
):
    print("  %-28s %s" % (desc, "presente" if sinal in txt else "ausente"))

print()
print("fim. nada foi alterado.")
