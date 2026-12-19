"""Diagnostica por que o app nao le os arquivos de uma pasta.

ACEITA ARQUIVO OU PASTA
  python ver_arquivo2.py <arquivo>     # testa um arquivo
  python ver_arquivo2.py <pasta>       # testa todos os documentos da pasta

Para cada arquivo mostra: classificacao, campos extraidos, estados e o
resultado da conferencia (o que faltou). Somente leitura.

USO TIPICO
  python ver_arquivo2.py "C:\\...\\PASTA_ANEXOS\\18106900545290"
"""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

EXT = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}

if len(sys.argv) < 2:
    sys.exit("uso: python ver_arquivo2.py <arquivo ou pasta>")

alvo = Path(sys.argv[1])
if not alvo.exists():
    print()
    print("caminho nao encontrado: %s" % alvo)
    print()
    print("dica: passe o caminho completo entre aspas, ou aponte para a")
    print("pasta da remessa dentro de PASTA_ANEXOS.")
    raise SystemExit(1)

if alvo.is_file():
    arquivos = [alvo]
else:
    arquivos = sorted(p for p in alvo.iterdir()
                      if p.is_file() and p.suffix.lower() in EXT)

if not arquivos:
    sys.exit("nenhum documento encontrado em %s" % alvo)

print()
print("=" * 72)
print("PASTA: %s" % (alvo if alvo.is_dir() else alvo.parent))
print("ARQUIVOS: %d" % len(arquivos))
print("=" * 72)

try:
    import config as cfg
    from document_classifier import classificar
    from pdf_reader import extrair_por_tipo
    from pipeline import conferir_remessa, _extrair_documento, _separar_por_tipo
except Exception as e:
    sys.exit("falha ao importar o projeto: %s: %s" % (type(e).__name__, e))

print()
print("REGRAS (config)")
for tipo in ("GUIA", "COMP_JADLOG", "COMP_CLIENTE"):
    t = getattr(cfg.TipoDoc, tipo, None)
    obrig = cfg.CAMPOS_OBRIGATORIOS.get(t, ())
    print("  %-13s %s" % (tipo, ", ".join(obrig) or "nenhum"))

for p in arquivos:
    print()
    print("-" * 72)
    print("%s  (%.2f MB)" % (p.name, p.stat().st_size / (1024 * 1024)))
    print("-" * 72)

    try:
        from PIL import Image
        with Image.open(p) as im:
            print("  imagem   : %dx%d px" % (im.width, im.height))
    except Exception:
        pass

    tipo = conf = None
    try:
        tipo, conf = classificar(p)
        print("  tipo     : %-16s confianca %s" % (tipo, conf))
    except Exception as e:
        print("  tipo     : FALHOU %s" % e)

    if tipo is None:
        continue
    if str(tipo).lower().endswith("desconhecido") or (conf or 0) < 0.3:
        print("  -> LAYOUT NAO RECONHECIDO: nenhum campo sera procurado")

    try:
        dados = extrair_por_tipo(p, tipo)
    except Exception as e:
        print("  extracao : FALHOU %s: %s" % (type(e).__name__, e))
        continue

    campos = {k: v for k, v in dados.items()
              if k not in ("texto", "_rotulos", "estados")}
    estados = dados.get("estados") or {}
    texto = (dados.get("texto") or "").strip()

    print("  texto    : %d caractere(s)%s" % (
        len(texto), "  <-- SEM TEXTO: sem OCR nao ha extracao" if not texto else ""))

    print("  campos   :")
    if not campos:
        print("     nenhum")
    for k, v in sorted(campos.items()):
        marca = ""
        if isinstance(v, str) and len(v) > 60:
            v = v[:60] + "..."
        print("     %-26s %r%s" % (k, v, marca))

    faltando = [c for c in cfg.CAMPOS_OBRIGATORIOS.get(tipo, ())
                if estados.get(c) != cfg.CAMPO_OK]
    if faltando:
        print("  FALTA    : %s" % ", ".join(faltando))
        for c in faltando:
            st = estados.get(c, "nao lido")
            print("     %-24s estado=%s" % (c, st))
    else:
        print("  FALTA    : nada, documento completo")

    if texto:
        print("  texto (5 linhas):")
        for l in [x for x in texto.splitlines() if x.strip()][:5]:
            print("     | %s" % l.strip()[:66])

print()
print("=" * 72)
print("CONFERENCIA DA REMESSA (como o pipeline julga)")
print("=" * 72)
try:
    docs = []
    for item in _separar_por_tipo(arquivos):
        pass
    grupos = _separar_por_tipo(arquivos)
    for tipo_, itens in grupos.items():
        for it in itens:
            docs.append(_extrair_documento(it))
    res = conferir_remessa(docs)
    print("  completa : %s" % res["completa"])
    print("  formato  : %s" % res.get("formato_guia"))
    if res["motivo"]:
        print("  motivo   : %s" % res["motivo"])
except Exception as e:
    print("  falhou: %s: %s" % (type(e).__name__, e))

print()
print("fim. nada foi alterado.")
