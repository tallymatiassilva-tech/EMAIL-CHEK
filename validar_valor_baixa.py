"""Verifica se o valor em baixa confianca existe literalmente no documento.

39 remessas tem valor_reembolso em baixa_confianca que coincide com a
guia. Se o numero foi lido, ele aparece no texto do comprovante. Se o
estado veio de fallback, o numero foi escolhido por heuristica e a
coincidencia com a guia pode ser artificial.

Somente leitura.
"""
import json
import re
from collections import Counter
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02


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


def texto_de(arq):
    """Texto do PDF ou OCR da imagem, quando possivel."""
    suf = arq.suffix.lower()

    if suf == ".pdf":
        for mod in ("pypdf", "PyPDF2"):
            try:
                m = __import__(mod)
            except ImportError:
                continue
            try:
                leitor = m.PdfReader(str(arq))
                return "\n".join(
                    (pg.extract_text() or "") for pg in leitor.pages
                ), "pdf"
            except Exception as e:
                return "", "pdf_erro:%s" % str(e)[:30]
        return "", "pdf_sem_lib"

    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return "", "imagem_sem_ocr"
    try:
        return pytesseract.image_to_string(
            Image.open(str(arq)), lang="por"
        ), "ocr"
    except Exception as e:
        return "", "ocr_erro:%s" % str(e)[:30]


def variantes(valor):
    """Formas em que o valor pode aparecer no texto."""
    s = "%.2f" % valor
    inteiro, centavos = s.split(".")
    milhar = "{:,}".format(float(s)).replace(",", ".")
    return {
        s,                                   # 1488.03
        s.replace(".", ","),                 # 1488,03
        "%s,%s" % (inteiro, centavos),
        "R$ %s,%s" % (inteiro, centavos),
        "R$%s,%s" % (inteiro, centavos),
        milhar,                              # 1.488,03
        "R$ " + milhar,
        inteiro + centavos,                  # 148803
    }


def aparece(valor, texto):
    if not texto:
        return None
    limpo = re.sub(r"\s+", " ", texto)
    for v in variantes(valor):
        if v in limpo:
            return True
    return False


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
        if c == alvo or sem == alvo or (c in alvo or alvo in c):
            if isinstance(campos, dict):
                estado = str(campos.get("valor_reembolso") or "")
            break
    if estado and not estado.startswith("ok"):
        g = num(reg.get("valor_guia")) or num(reg.get("valor_pago_jadlog"))
        if g is not None and abs(v - g) <= TOL:
            alvos.append((reg.get("numero_remessa"), v, g, caminho, estado))

print("remessas a verificar:", len(alvos))
print()

contagem = Counter()
achados = []
nao_achados = []
sem_texto = []

for remessa, v, g, caminho, estado in alvos:
    arq = resolver(caminho, remessa)
    if arq is None:
        contagem["arquivo ausente"] += 1
        continue
    texto, origem = texto_de(arq)
    if not texto:
        sem_texto.append((remessa, origem, arq.name, v))
        contagem["sem texto: " + origem.split(":")[0]] += 1
        continue
    achou = aparece(v, texto)
    if achou:
        achados.append((remessa, v, origem, arq.name))
        contagem["valor no texto"] += 1
    else:
        nao_achados.append((remessa, v, origem, arq.name, len(texto)))
        contagem["valor AUSENTE do texto"] += 1

print("=" * 76)
print("RESULTADO")
print("=" * 76)
for k, n in contagem.most_common():
    print("  %-30s %3d" % (k + ":", n))

print()
print("=" * 76)
print("VALOR ENCONTRADO NO TEXTO (%d) - leitura real" % len(achados))
print("=" * 76)
for remessa, v, origem, nome in achados[:15]:
    print("  %-18s %10.2f  [%s] %s" % (remessa, v, origem, nome[:40]))
if len(achados) > 15:
    print("  ... e mais", len(achados) - 15)

print()
print("=" * 76)
print("VALOR AUSENTE DO TEXTO (%d) - possivel fallback" % len(nao_achados))
print("=" * 76)
for remessa, v, origem, nome, tam in nao_achados[:20]:
    print("  %-18s %10.2f  [%s] %s (%d chars)"
          % (remessa, v, origem, nome[:32], tam))
if len(nao_achados) > 20:
    print("  ... e mais", len(nao_achados) - 20)

print()
print("=" * 76
      )
print("SEM TEXTO EXTRAIVEL (%d)" % len(sem_texto))
print("=" * 76)
for remessa, origem, nome, v in sem_texto[:12]:
    print("  %-18s %10.2f  %-18s %s" % (remessa, v, origem, nome[:36]))
