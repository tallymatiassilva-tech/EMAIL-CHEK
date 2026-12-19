"""Mostra por que o app nao le um arquivo especifico. Somente leitura.

USO
  python ver_arquivo.py "C:\\caminho\\do\\arquivo.jpg"
  python ver_arquivo.py            # le o nome da variavel ALVO abaixo
"""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ALVO = "2903f336d5547b1d0ec6d322b080d0ba.jpg"
if len(sys.argv) > 1:
    ALVO = sys.argv[1]

p = Path(ALVO)
if not p.is_file():
    sys.exit("arquivo nao encontrado: %s" % p)

def linha(c="-"):
    print(c * 72)

print()
linha("=")
print("1. ARQUIVO")
linha("=")
print("  nome     : %s" % p.name)
print("  tamanho  : %.2f MB" % (p.stat().st_size / (1024 * 1024)))
print("  extensao : %s" % p.suffix.lower())

try:
    from PIL import Image
    with Image.open(p) as im:
        print("  dimensoes: %dx%d px  (%s)" % (im.width, im.height, im.mode))
        dpi = im.info.get("dpi")
        print("  dpi      : %s" % (dpi or "nao informado"))
except Exception as e:
    print("  Pillow   : indisponivel (%s)" % e)

print()
linha("=")
print("2. CONFIG: o que e exigido deste tipo")
linha("=")
try:
    import config as cfg
    print("  EXT_TEXTO   : %s" % sorted(getattr(cfg, "EXT_TEXTO", [])))
    print("  EXT_IGNORAR : %s" % sorted(getattr(cfg, "EXT_IGNORAR", [])))
    for tipo in ("COMP_CLIENTE", "COMP_JADLOG", "GUIA"):
        t = getattr(cfg.TipoDoc, tipo, None)
        obrig = cfg.CAMPOS_OBRIGATORIOS.get(t, ())
        print("  %-13s obrigatorios: %s" % (tipo, ", ".join(obrig) or "nenhum"))
except Exception as e:
    print("  config: %s" % e)

print()
linha("=")
print("3. CLASSIFICACAO")
linha("=")
tipo = conf = None
try:
    from document_classifier import classificar
    tipo, conf = classificar(p)
    print("  tipo      : %s" % tipo)
    print("  confianca : %s" % conf)
    if str(tipo) in ("DESCONHECIDO", "desconhecido") or (conf or 0) < 0.3:
        print("  -> layout nao reconhecido: nenhum campo sera procurado")
except Exception as e:
    print("  FALHOU: %s: %s" % (type(e).__name__, e))

print()
linha("=")
print("4. EXTRACAO")
linha("=")
campos = {}
estados = {}
if tipo is not None:
    try:
        from pdf_reader import extrair_por_tipo
        dados = extrair_por_tipo(p, tipo)
        campos = {k: v for k, v in dados.items()
                  if k not in ("texto", "_rotulos", "estados")}
        estados = dados.get("estados", {}) or {}
        print("  completo  : %s" % dados.get("completo"))
        print("  formato   : %s" % dados.get("formato"))
        texto = dados.get("texto") or ""
        print("  texto     : %d caractere(s)" % len(texto))
        print()
        print("  campos extraidos:")
        if not campos:
            print("     nenhum")
        for k, v in sorted(campos.items()):
            print("     %-28s %r" % (k, v))
        print()
        print("  estados:")
        if not estados:
            print("     nenhum")
        for k, v in sorted(estados.items()):
            print("     %-28s %s" % (k, v))
        if texto:
            print()
            print("  primeiras linhas do texto:")
            for l in texto.splitlines()[:12]:
                if l.strip():
                    print("     | %s" % l.strip()[:70])
    except Exception as e:
        print("  FALHOU: %s: %s" % (type(e).__name__, e))
else:
    print("  pulado: sem classificacao")

print()
linha("=")
print("5. OCR DIRETO (ignora classificador)")
linha("=")
try:
    import pytesseract
    from PIL import Image as _Img
    print("  pytesseract : instalado")
    try:
        print("  tesseract   : %s" % pytesseract.get_tesseract_version())
    except Exception as e:
        print("  tesseract   : NAO ENCONTRADO no PATH (%s)" % type(e).__name__)
        print("    -> sem ele, nenhum OCR roda e todo campo fica NAO_LIDO")
    try:
        with _Img.open(p) as im:
            bruto = pytesseract.image_to_string(im, lang="por")
        print()
        print("  texto OCR (%d caracteres):" % len(bruto.strip()))
        for l in [x for x in bruto.splitlines() if x.strip()][:15]:
            print("     | %s" % l.strip()[:70])
    except Exception as e:
        print("  OCR falhou: %s: %s" % (type(e).__name__, e))
except ImportError:
    print("  pytesseract : AUSENTE  (pip install pytesseract)")

print()
linha("=")
print("6. HIPOTESE DA DATA")
linha("=")
from datetime import datetime
alvos = [str(v) for v in campos.values() if isinstance(v, str)]
alvos += ["21/agosto/2026", "21/08/2026", "2026-08-21"]
formatos = ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y",
            "%d/%B/%Y", "%d/%b/%Y", "%d de %B de %Y"]
print("  formatos que o projeto costuma aceitar e o que cada um le:")
for a in dict.fromkeys(alvos):
    ok = None
    for f in formatos:
        try:
            ok = datetime.strptime(a.strip(), f).date()
            print("     %-18r -> %s  (%s)" % (a[:16], ok, f))
            break
        except (ValueError, TypeError):
            continue
    if ok is None:
        print("     %-18r -> NAO PARSEADO" % a[:16])

print()
print("fim. nada foi alterado.")
