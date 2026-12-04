"""Raio-x das INCOMPLETA depois do patch de valor.

1. Conta as INCOMPLETA por campo culpado.
2. Mostra onde estao as 15 que liberam com a regra de valor.
3. Lista as remessas sem caminho de guia gravado.
4. Imprime o texto de 5 comprovantes com data nao lida, para desenhar
   o patch de data.

Somente leitura.
"""
import re
from collections import Counter
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

LIBERAM = (
    "18110000429876", "18165701085510", "18110000420140",
    "10084331045610", "18203400179482", "18226901205824",
    "18110000431976", "18226901141285", "18115600331652",
    "18121604876318", "18165701145226", "18203400183576",
    "18165701089042", "18198100353520", "18165701142981",
)


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def texto(arq):
    """Texto do PDF ou OCR, usando as libs e o tesseract do projeto."""
    sufixo = arq.suffix.lower()
    if sufixo == ".pdf":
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
        if sufixo == ".pdf":
            doc = fitz.open(str(arq))
            partes = []
            for pg in list(doc)[:2]:
                pix = pg.get_pixmap(dpi=getattr(config, "OCR_DPI", 300))
                img = Image.frombytes(
                    "RGB", [pix.width, pix.height], pix.samples
                )
                partes.append(pytesseract.image_to_string(img, lang=lingua))
            doc.close()
            return "\n".join(partes), "ocr_pdf"
        return pytesseract.image_to_string(
            Image.open(str(arq)), lang=lingua
        ), "ocr"
    except Exception as e:
        return "", "erro: %s" % str(e)[:40]


print("=" * 76)
print("1. INCOMPLETA POR CAMPO CULPADO")
print("=" * 76)
incompletas = [r for r in db.listar() if r.get("status") == "INCOMPLETA"]
campos = Counter()
sem_guia = []
for reg in incompletas:
    motivo = str(reg.get("motivo_incompleta") or "")
    if not reg.get("caminho_guia"):
        sem_guia.append(reg.get("numero_remessa"))
    if "Guia fiscal" in motivo:
        campos["guia ausente"] += 1
    for campo, rotulo in (
        ("valor_reembolso", "Valor do reembolso"),
        ("data_reembolso", "Data do reembolso"),
        ("valor_guia", "Valor da guia"),
        ("vencimento", "Vencimento"),
        ("cnpj", "CNPJ"),
        ("valor_pago_jadlog", "Valor pago"),
        ("data_pagamento", "Data do pagamento"),
    ):
        if rotulo in motivo:
            campos[campo] += 1
    if not motivo:
        campos["(sem motivo gravado)"] += 1

print("  total INCOMPLETA:", len(incompletas))
print()
for k, n in campos.most_common():
    print("  %-26s %3d" % (k + ":", n))

print()
print("=" * 76)
print("2. AS 15 DA REGRA DE VALOR")
print("=" * 76)
mapa = {r.get("numero_remessa"): r for r in db.listar()}
for remessa in LIBERAM:
    reg = mapa.get(remessa) or {}
    status = reg.get("status") or "(nao encontrada)"
    motivo = str(reg.get("motivo_incompleta") or "")[:52]
    marca = "OK " if status != "INCOMPLETA" else "-> "
    print("  %s%-18s %-16s %s" % (marca, remessa, status, motivo))

print()
print("=" * 76)
print("3. SEM CAMINHO DE GUIA (%d)" % len(sem_guia))
print("=" * 76)
for remessa in sem_guia:
    reg = mapa.get(remessa) or {}
    print("  %-18s comprovante: %s" % (
        remessa,
        "sim" if reg.get("caminho_comp_cliente") else "nao",
    ))

print()
print("=" * 76)
print("4. DATA NAO LIDA: TEXTO DE 5 COMPROVANTES")
print("=" * 76)
alvo = [
    r for r in incompletas
    if "Data do reembolso" in str(r.get("motivo_incompleta") or "")
    and r.get("caminho_comp_cliente")
][:5]

for reg in alvo:
    remessa = reg.get("numero_remessa")
    arq = resolver(reg["caminho_comp_cliente"], remessa)
    print()
    print("-" * 76)
    print("%s | %s" % (remessa, arq.name if arq else "arquivo nao localizado"))
    print("-" * 76)
    if arq is None:
        continue
    bruto, origem = texto(arq)
    if not bruto.strip():
        print("  sem texto:", origem)
        continue
    print("  origem: %s | %d chars" % (origem, len(bruto)))
    achados = re.findall(
        r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2}\s+de\s+\w+\s+de\s+\d{4}",
        bruto,
    )
    print("  datas no texto:", ", ".join(dict.fromkeys(achados)) or "nenhuma")
    print("  linhas com data ou valor:")
    mostradas = 0
    for linha in bruto.split("\n"):
        l = linha.strip()
        if not l:
            continue
        if re.search(r"\d{2}[/.-]\d{2}[/.-]\d{2,4}|R\$|,\d{2}", l):
            print("     ", l[:88])
            mostradas += 1
            if mostradas >= 10:
                break
