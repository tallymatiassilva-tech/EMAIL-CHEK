"""Diagnostico dos dois maiores bloqueios que sobraram.

1. Onde data_vencimento e lido no codigo (e se decide algo).
2. Texto real das guias com vencimento faltando.
3. Por que o valor nao sai da familia 181705 (PDFs numericos).

Somente leitura.
"""
import re
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

FAMILIA = ("18170500877761", "18170500879144", "18170500879259",
           "18170500879427", "18170500879431")


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def texto_de(arq):
    suf = arq.suffix.lower()
    if suf == ".pdf":
        try:
            import fitz
            doc = fitz.open(str(arq))
            bruto = "\n".join(pg.get_text() for pg in doc)
            doc.close()
            if len(bruto.strip()) >= getattr(config, "OCR_MIN_CHARS_PDF", 80):
                return bruto, "pdf"
        except Exception:
            pass
    cmd = getattr(config, "TESSERACT_CMD", None)
    if not cmd:
        return "", "sem tesseract"
    try:
        import fitz
        import pytesseract
        from PIL import Image
        pytesseract.pytesseract.tesseract_cmd = str(cmd)
        lingua = getattr(config, "TESSERACT_LANG", "por")
        if suf == ".pdf":
            doc = fitz.open(str(arq))
            partes = []
            for pg in list(doc)[:2]:
                pix = pg.get_pixmap(dpi=getattr(config, "OCR_DPI", 300))
                img = Image.frombytes(
                    "RGB", [pix.width, pix.height], pix.samples
                )
                partes.append(pytesseract.image_to_string(img, lang=lingua))
            doc.close()
            return "\n".join(partes), "ocr"
        return pytesseract.image_to_string(
            Image.open(str(arq)), lang=lingua
        ), "ocr"
    except Exception as e:
        return "", "erro: %s" % str(e)[:40]


def datas(texto):
    vistas = []
    for d, m, a in re.findall(
        r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b", texto
    ):
        d, m, a = int(d), int(m), int(a)
        if a < 100:
            a += 2000
        if 1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100:
            n = "%02d/%02d/%d" % (d, m, a)
            if n not in vistas:
                vistas.append(n)
    return vistas


def contexto(texto, padrao):
    linhas = [l.rstrip() for l in texto.split("\n")]
    saida = []
    for i, l in enumerate(linhas):
        if re.search(padrao, l, re.IGNORECASE):
            ini, fim = max(0, i - 1), min(len(linhas), i + 3)
            trecho = " / ".join(
                x.strip() for x in linhas[ini:fim] if x.strip()
            )
            saida.append(trecho[:110])
    return saida[:5]


print("=" * 76)
print("1. onde data_vencimento aparece no codigo")
print("=" * 76)
achou = False
for arq in sorted(Path.cwd().glob("*.py")):
    try:
        linhas = arq.read_text(
            encoding="utf-8-sig", errors="ignore"
        ).splitlines()
    except OSError:
        continue
    for i, l in enumerate(linhas, 1):
        b = l.lower()
        if "vencimento" not in b:
            continue
        if b.strip().startswith("#"):
            continue
        print("  %-22s L%-5d %s" % (arq.name, i, l.strip()[:76]))
        achou = True
if not achou:
    print("  nenhuma linha ativa com vencimento")

print()
print("=" * 76)
print("2. guias com vencimento faltando")
print("=" * 76)
alvos = [
    r for r in db.listar()
    if r.get("status") == "INCOMPLETA"
    and "Vencimento" in str(r.get("motivo_incompleta") or "")
][:6]

for reg in alvos:
    remessa = reg.get("numero_remessa")
    arq = resolver(reg.get("caminho_guia") or "", remessa)
    print()
    print("-" * 76)
    print("%s | %s" % (
        remessa, arq.name if arq else "guia nao localizada"
    ))
    print("-" * 76)
    if arq is None:
        continue
    bruto, origem = texto_de(arq)
    if not bruto.strip():
        print("  sem texto:", origem)
        continue
    print("  origem: %s | %d chars" % (origem, len(bruto)))
    print("  datas no texto:", ", ".join(datas(bruto)) or "nenhuma")
    perto = contexto(bruto, r"venc|dt\.?\s*venc|limite")
    if perto:
        print("  perto de vencimento:")
        for t in perto:
            print("     ", t)
    else:
        print("  nenhuma ocorrencia de vencimento no texto")

print()
print("=" * 76)
print("3. familia 181705: por que o valor nao sai")
print("=" * 76)
for remessa in FAMILIA:
    reg = db.buscar_por_remessa(remessa) or {}
    arq = resolver(reg.get("caminho_comp_cliente") or "", remessa)
    print()
    print("-" * 76)
    print("%s | guia %s | comprovante %s" % (
        remessa,
        reg.get("valor_guia"),
        arq.name if arq else "nao localizado",
    ))
    print("-" * 76)
    if arq is None:
        continue
    bruto, origem = texto_de(arq)
    if not bruto.strip():
        print("  sem texto:", origem)
        continue
    print("  origem: %s | %d chars" % (origem, len(bruto)))
    valores = re.findall(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}", bruto)
    print("  valores no texto:", ", ".join(dict.fromkeys(valores))[:90] or "nenhum")
    print("  linhas com valor ou total:")
    mostradas = 0
    for linha in bruto.split("\n"):
        l = linha.strip()
        if l and re.search(r",\d{2}|R\$|total|valor", l, re.IGNORECASE):
            print("     ", l[:88])
            mostradas += 1
            if mostradas >= 8:
                break
