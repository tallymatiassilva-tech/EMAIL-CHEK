"""Duas perguntas que faltam, mais a prova do fix de data. Somente leitura.

1. O valor pode sair certo lendo SO a faixa do valor, ampliada?
   A secao 3 anterior saiu vazia porque usei lang="por" e talvez esse
   idioma nao esteja instalado: cada chamada falhava e o except pulava.
   Aqui os idiomas sao detectados antes e ha fallback.

2. Por que a data 21/agosto/2026, que ESTA no texto, nao entrou?
   _data_extenso existe (linha 1754). Aqui ela e impressa junto com os
   helpers de valor, para o patch mirar o ponto exato.

E ainda: prova que um mapa manual de meses le a data, sem depender de
locale do sistema.

NADA E ALTERADO.
"""
import ast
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


# ================================================================ 1
print()
linha("=")
print("1. MOTOR DE OCR E IDIOMAS")
linha("=")
try:
    import pytesseract
    print("  versao tesseract : %s" % pytesseract.get_tesseract_version())
    idiomas = pytesseract.get_languages(config="")
    print("  idiomas          : %s" % ", ".join(idiomas))
    if "por" in idiomas:
        LANG = "por"
    elif "eng" in idiomas:
        LANG = "eng"
    else:
        LANG = ""
    print("  idioma usado     : %r" % LANG)
    print("  portugues        : %s" % ("SIM" if "por" in idiomas
                                       else "NAO <-- secao 3 vazia foi por isso"))
except Exception as e:
    sys.exit("  pytesseract indisponivel: %s" % e)

# ================================================================ 2
print()
linha("=")
print("2. TENTATIVA DE LER O VALOR EM FAIXA AMPLIADA")
linha("=")
from PIL import Image, ImageOps

try:
    with Image.open(ALVO) as im:
        base = im.convert("L")
        W, H = base.size
        print("  imagem: %dx%d" % (W, H))
except Exception as e:
    sys.exit("  falha ao abrir: %s" % e)

# a linha do valor fica logo abaixo da data, no bloco do topo.
# Testa tres janelas verticais, porque o cabecalho varia de app para app.
JANELAS = [(0.14, 0.24), (0.18, 0.30), (0.10, 0.34)]
ESCALAS = [3, 4]
PSMS = [7, 6]

achados = []
for j0, j1 in JANELAS:
    recorte = base.crop((0, int(H * j0), W, int(H * j1)))
    recorte = ImageOps.autocontrast(recorte)
    for esc in ESCALAS:
        img = recorte.resize((recorte.width * esc, recorte.height * esc),
                             Image.LANCZOS)
        for psm in PSMS:
            cfg = "--psm %d" % psm
            try:
                if LANG:
                    t = pytesseract.image_to_string(img, lang=LANG, config=cfg)
                else:
                    t = pytesseract.image_to_string(img, config=cfg)
            except Exception as e:
                print("  faixa %.2f-%.2f x%d psm%d -> ERRO %s"
                      % (j0, j1, esc, psm, type(e).__name__))
                continue
            limpo = " ".join(t.split())
            m = re.search(r"R\$\s*([\d.,º?°]{2,12})", limpo)
            bruto = m.group(1) if m else ""
            print("  faixa %.2f-%.2f x%d psm%d -> %-14r  %s"
                  % (j0, j1, esc, psm, bruto[:14], limpo[:52]))
            if bruto:
                achados.append((bruto, j0, j1, esc, psm))

print()
if not achados:
    print("  nenhuma faixa devolveu algo parecido com valor")
else:
    print("  resumo dos valores lidos: %s"
          % sorted({a[0] for a in achados}))
    bons = [a for a in achados
            if re.sub(r"\D", "", a[0]) in ("1342", "134200")]
    print("  candidatos a 13,42     : %d" % len(bons))
    for b in bons[:4]:
        print("     %r  (faixa %.2f-%.2f, x%d, psm%d)"
              % (b[0], b[1], b[2], b[3], b[4]))

# ================================================================ 3
print()
linha("=")
print("3. PROVA: MAPA MANUAL DE MESES LE A DATA")
linha("=")
MESES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "março": 3, "abril": 4,
    "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9,
    "outubro": 10, "novembro": 11, "dezembro": 12,
}
AMOSTRAS = ["21/agosto/2026", "21/08/2026", "1 de setembro de 2026",
            "21/agosto/2026 às 12:34:40."]
for a in AMOSTRAS:
    m = re.search(r"(\d{1,2})\s*/\s*([a-zA-ZçÇ]{3,})\s*/\s*(\d{4})", a)
    if m and m.group(2).lower() in MESES:
        print("  %-28r -> %04d-%02d-%02d  (mes por extenso)"
              % (a[:26], int(m.group(3)), MESES[m.group(2).lower()],
                 int(m.group(1))))
        continue
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", a)
    if m:
        print("  %-28r -> %04d-%02d-%02d  (numerico)"
              % (a[:26], int(m.group(3)), int(m.group(2)), int(m.group(1))))
        continue
    print("  %-28r -> NAO PARSEADO" % a[:26])

# ================================================================ 4
print()
linha("=")
print("4. POR QUE _data_extenso NAO PEGOU")
linha("=")
p = Path("pdf_reader.py")
if not p.is_file():
    sys.exit("pdf_reader.py nao encontrado")

txt = p.read_text(encoding="utf-8-sig")
arv = ast.parse(txt)


def fonte(nome, limite=48):
    for n in ast.walk(arv):
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            seg = ast.get_source_segment(txt, n) or ""
            ls = seg.splitlines()
            corpo = "\n".join("  | " + l for l in ls[:limite])
            resto = "" if len(ls) <= limite else \
                "\n  | ... (%d linhas a mais)" % (len(ls) - limite)
            return "  %s  linhas %d-%d\n%s%s" % (nome, n.lineno,
                                                 n.end_lineno, corpo, resto)
    return "  %s: NAO ENCONTRADA" % nome


for nome in ("_data_extenso", "_buscar_data_por_rotulo"):
    print()
    print(fonte(nome))

print()
print("=" * 72)
print("5. HELPERS DE VALOR")
print("=" * 72)
for nome in ("_buscar_valor_por_rotulo", "_maior_valor_seguro",
             "_valor_ponto_unico"):
    print()
    print(fonte(nome, limite=34))

print()
print("=" * 72)
print("6. PATCHES JA APLICADOS?")
print("=" * 72)
for sinal, desc in (
    ("MESES", "mapa de meses no pdf_reader"),
    ("data_extenso_v2", "marcador do patch v2"),
    ("_valor_ponto_unico", "fallback de valor por ponto unico"),
    ("_maior_valor_seguro", "fallback de maior valor"),
):
    print("  %-28s %s" % (desc, "presente" if sinal in txt else "ausente"))

print()
print("fim. nada foi alterado.")
