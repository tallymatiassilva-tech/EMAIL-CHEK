"""Descobre a extracao que o projeto ja usa e valida os 39 valores.

O teste anterior falhou por biblioteca: pypdf/PyPDF2 ausentes e
tesseract fora do PATH. Este script primeiro descobre o que existe
(pdfplumber, fitz, pdfminer, pypdf) e qual caminho o pdf_reader usa,
depois procura o valor de baixa confianca no texto extraido.

Somente leitura.
"""
import importlib
import json
import os
import re
from collections import Counter
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02

print("=" * 78)
print("1. BIBLIOTECAS DISPONIVEIS")
print("=" * 78)
libs = {}
for nome in ("pdfplumber", "fitz", "pdfminer", "pypdf", "PyPDF2",
             "pytesseract", "PIL", "docx2txt"):
    try:
        m = importlib.import_module(nome)
        libs[nome] = getattr(m, "__version__", "ok")
        print("  %-12s %s" % (nome, libs[nome]))
    except ImportError:
        print("  %-12s AUSENTE" % nome)

print()
print("=" * 78)
print("2. CAMINHO DE TESSERACT NO PROJETO")
print("=" * 78)
achou_tess = False
for nome in sorted(dir(config)):
    if "TESSERACT" in nome.upper() or "OCR" in nome.upper():
        print("  %s = %r" % (nome, getattr(config, nome)))
        achou_tess = True
if not achou_tess:
    print("  nenhuma constante TESSERACT/OCR no config")

tcmd = None
for nome in ("TESSERACT_CMD", "TESSERACT_PATH", "CAMINHO_TESSERACT"):
    v = getattr(config, nome, None)
    if v:
        tcmd = str(v)
        break
if not tcmd:
    for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        if os.path.isfile(p):
            tcmd = p
            break
print("  tesseract usavel:", tcmd or "nao encontrado")

print()
print("=" * 78)
print("3. FUNCOES DE EXTRACAO NO pdf_reader")
print("=" * 78)
try:
    import pdf_reader
    nomes = [n for n in dir(pdf_reader)
             if any(k in n.lower() for k in
                    ("texto", "extrair", "ocr", "pdf", "imagem"))]
    for n in nomes[:24]:
        print("  ", n)
except Exception as e:
    print("  nao importou:", e)


def extrair(arq):
    suf = arq.suffix.lower()

    if suf == ".pdf":
        if "pdfplumber" in libs:
            try:
                import pdfplumber
                with pdfplumber.open(str(arq)) as pdf:
                    return "\n".join((p.extract_text() or "") for p in pdf.pages), "pdfplumber"
            except Exception as e:
                return "", "pdfplumber_erro:%s" % str(e)[:26]
        if "fitz" in libs:
            try:
                import fitz
                doc = fitz.open(str(arq))
                txt = "\n".join(p.get_text() for p in doc)
                doc.close()
                return txt, "fitz"
            except Exception as e:
                return "", "fitz_erro:%s" % str(e)[:26]
        if "pdfminer" in libs:
            try:
                from pdfminer.high_level import extract_text
                return extract_text(str(arq)), "pdfminer"
            except Exception as e:
                return "", "pdfminer_erro:%s" % str(e)[:26]
        if "pypdf" in libs:
            try:
                import pypdf
                r = pypdf.PdfReader(str(arq))
                return "\n".join((p.extract_text() or "") for p in r.pages), "pypdf"
            except Exception as e:
                return "", "pypdf_erro:%s" % str(e)[:26]
        return "", "pdf_sem_lib"

    if "pytesseract" in libs and tcmd:
        try:
            import pytesseract
            from PIL import Image
            pytesseract.pytesseract.tesseract_cmd = tcmd
            return pytesseract.image_to_string(
                Image.open(str(arq)), lang="por"), "ocr"
        except Exception as e:
            return "", "ocr_erro:%s" % str(e)[:26]

    return "", "imagem_sem_ocr" if suf in (".png", ".jpg", ".jpeg") else "nao_suportado"


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def variantes(valor):
    s = "%.2f" % valor
    inteiro, cent = s.split(".")
    mil = "{:,.2f}".format(valor).replace(",", "X").replace(".", ",").replace("X", ".")
    return {s, s.replace(".", ","), "%s,%s" % (inteiro, cent),
            "R$ %s,%s" % (inteiro, cent), "R$%s,%s" % (inteiro, cent),
            mil, "R$ " + mil, inteiro + cent}


def aparece(valor, texto):
    limpo = re.sub(r"\s+", " ", texto)
    return any(v in limpo for v in variantes(valor))


alvos = []
for reg in db.listar():
    if reg.get("status") != "INCOMPLETA":
        continue
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue
    v = num(reg.get("valor_reembolso_cliente"))
    if v is None:
        continue
    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            continue
    if not isinstance(bruto, dict):
        continue
    alvo = Path(str(caminho)).name.lower()
    estado = None
    for chave, campos in bruto.items():
        c = str(chave).lower()
        sem = c.replace("comprovante_cliente_", "", 1)
        if c == alvo or sem == alvo or c in alvo or alvo in c:
            if isinstance(campos, dict):
                estado = str(campos.get("valor_reembolso") or "")
            break
    if estado and not estado.startswith("ok"):
        g = num(reg.get("valor_guia")) or num(reg.get("valor_pago_jadlog"))
        if g is not None and abs(v - g) <= TOL:
            alvos.append((reg.get("numero_remessa"), v, caminho, estado))

print()
print("=" * 78)
print("4. VALIDACAO (%d remessas)" % len(alvos))
print("=" * 78)

contagem = Counter()
achados, ausentes, sem_texto = [], [], []

for remessa, v, caminho, estado in alvos:
    arq = resolver(caminho, remessa)
    if arq is None:
        contagem["arquivo ausente"] += 1
        continue
    texto, origem = extrair(arq)
    if not texto or not texto.strip():
        sem_texto.append((remessa, v, origem, arq.name))
        contagem["sem texto: " + origem.split(":")[0]] += 1
        continue
    if aparece(v, texto):
        achados.append((remessa, v, origem, arq.name))
        contagem["valor no texto: " + origem] += 1
    else:
        ausentes.append((remessa, v, origem, arq.name, len(texto)))
        contagem["valor AUSENTE: " + origem] += 1

print()
for k, n in contagem.most_common():
    print("  %-38s %3d" % (k + ":", n))

print()
print("--- VALOR NO TEXTO (%d) ---" % len(achados))
for remessa, v, origem, nome in achados[:20]:
    print("  %-18s %9.2f [%s] %s" % (remessa, v, origem, nome[:36]))

print()
print("--- VALOR AUSENTE DO TEXTO (%d) ---" % len(ausentes))
for remessa, v, origem, nome, tam in ausentes[:20]:
    print("  %-18s %9.2f [%s] %s (%d chars)"
          % (remessa, v, origem, nome[:30], tam))

print()
print("--- SEM TEXTO (%d) ---" % len(sem_texto))
for remessa, v, origem, nome in sem_texto[:20]:
    print("  %-18s %9.2f %-24s %s" % (remessa, v, origem, nome[:32]))
