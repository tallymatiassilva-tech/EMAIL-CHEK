"""Acha o arquivo e a pasta de anexos do projeto, e diagnostica.

RESOLVE DOIS PROBLEMAS
  1. ver_arquivo.py procurava um nome fixo na pasta atual; o JPG baixado
     pelo navegador vai para Downloads.
  2. PASTA_ANEXOS nao existe no caminho digitado: o real vem de
     config.PASTA_ANEXOS_PADRAO. Aqui ele e descoberto, nao chutado.

O QUE FAZ
  1. imprime os caminhos do config e se existem
  2. lista as primeiras remessas da pasta de anexos
  3. procura o arquivo em Downloads, Desktop, Documentos e no projeto
  4. se achar, roda classificacao, extracao e conferencia

SOMENTE LEITURA. Nada e alterado.

USO
  python achar_e_ver.py                       # procura 2903f336*
  python achar_e_ver.py padrao_outro          # procura outro nome
  python achar_e_ver.py nome.jpg              # testa um arquivo/pasta
"""
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

EXT = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
PADRAO = "2903f336*"


def linha(c="-", n=72):
    print(c * n)


print()
linha("=")
print("1. CAMINHOS DO CONFIG")
linha("=")

anexos = None
try:
    import config as cfg
    for nome in ("PASTA_ANEXOS_PADRAO", "PASTA_BASE", "PASTA_DADOS",
                 "DB_PATH", "PASTA_EXPORTACAO"):
        v = getattr(cfg, nome, None)
        if v is None:
            continue
        p = Path(str(v))
        print("  %-22s %s" % (nome, p))
        print("  %-22s existe: %s" % ("", "SIM" if p.exists() else "NAO"))
        if nome == "PASTA_ANEXOS_PADRAO" and p.is_dir():
            anexos = p
except Exception as e:
    print("  falha ao ler config: %s" % e)

if anexos:
    print()
    print("  primeiras remessas em %s:" % anexos)
    subs = sorted(d for d in anexos.iterdir() if d.is_dir())
    print("     total: %d" % len(subs))
    for d in subs[:10]:
        n = len([f for f in d.iterdir()
                 if f.is_file() and f.suffix.lower() in EXT])
        print("     %-20s %d documento(s)" % (d.name, n))
    if len(subs) > 10:
        print("     ... e mais %d" % (len(subs) - 10))

# ---------------------------------------------------------------- procurar
print()
linha("=")
print("2. PROCURA DO ARQUIVO")
linha("=")

arg = sys.argv[1] if len(sys.argv) > 1 else None
alvo = None
arquivos = []

if arg:
    p = Path(arg)
    if p.exists():
        if p.is_dir():
            arquivos = sorted(f for f in p.iterdir()
                              if f.is_file() and f.suffix.lower() in EXT)
            print("  pasta informada: %s (%d arquivo(s))" % (p, len(arquivos)))
            alvo = p
        else:
            arquivos = [p]
            print("  arquivo informado: %s" % p)
            alvo = p
    else:
        PADRAO = arg
        print("  %r nao existe; usando como padrao de busca" % arg)

if not arquivos:
    candidatos = [Path.home() / "Downloads", Path.home() / "Desktop",
                  Path.home() / "Documents", Path.cwd()]
    vistos = 0
    for base in candidatos:
        if not base.is_dir():
            continue
        try:
            achados = [f for f in base.glob(PADRAO)
                       if f.is_file() and f.suffix.lower() in EXT]
        except Exception:
            achados = []
        if achados:
            print("  em %s:" % base)
            for f in achados:
                print("     %s  (%.2f MB)" % (f.name,
                                              f.stat().st_size / 1024 / 1024))
                arquivos.append(f)
                vistos += 1
    if not arquivos:
        print("  nenhum arquivo com padrao %r em Downloads, Desktop," % PADRAO)
        print("  Documentos ou na pasta atual.")
        print()
        print("  Como resolver: abra o anexo no chat, clique em baixar, e")
        print("  rode este script de novo. Ele vai achar em Downloads.")

if not arquivos:
    print()
    print("fim. nada foi alterado.")
    raise SystemExit(0)

# ---------------------------------------------------------------- diag
print()
linha("=")
print("3. DIAGNOSTICO")
linha("=")

try:
    from document_classifier import classificar
    from pdf_reader import extrair_por_tipo
    from pipeline import conferir_remessa, _extrair_documento, _separar_por_tipo
except Exception as e:
    sys.exit("falha ao importar o projeto: %s: %s" % (type(e).__name__, e))

for f in arquivos:
    print()
    linha()
    print("%s  (%.2f MB)" % (f.name, f.stat().st_size / 1024 / 1024))
    linha()

    try:
        from PIL import Image
        with Image.open(f) as im:
            print("  imagem   : %dx%d px" % (im.width, im.height))
    except Exception:
        pass

    tipo = conf = None
    try:
        tipo, conf = classificar(f)
        print("  tipo     : %-18s confianca %s" % (tipo, conf))
    except Exception as e:
        print("  tipo     : FALHOU %s" % e)
        continue

    if str(tipo).lower().endswith("desconhecido") or (conf or 0) < 0.3:
        print("  -> LAYOUT NAO RECONHECIDO: nenhum campo sera procurado")

    try:
        dados = extrair_por_tipo(f, tipo)
    except Exception as e:
        print("  extracao : FALHOU %s: %s" % (type(e).__name__, e))
        continue

    campos = {k: v for k, v in dados.items()
              if k not in ("texto", "_rotulos", "estados")}
    estados = dados.get("estados") or {}
    texto = (dados.get("texto") or "").strip()

    aviso = "" if texto else "  <-- SEM TEXTO: dependia de OCR"
    print("  texto    : %d caractere(s)%s" % (len(texto), aviso))
    print("  campos   :")
    if not campos:
        print("     nenhum")
    for k, v in sorted(campos.items()):
        if isinstance(v, str) and len(v) > 52:
            v = v[:52] + "..."
        print("     %-26s %r" % (k, v))

    try:
        import config as cfg2
        faltando = [c for c in cfg2.CAMPOS_OBRIGATORIOS.get(tipo, ())
                    if estados.get(c) != cfg2.CAMPO_OK]
    except Exception:
        faltando = []
    if faltando:
        print("  FALTA    :")
        for c in faltando:
            print("     %-24s estado=%s" % (c, estados.get(c, "nao lido")))
    else:
        print("  FALTA    : nada")

    if texto:
        print("  texto (5 linhas):")
        for l in [x for x in texto.splitlines() if x.strip()][:5]:
            print("     | %s" % l.strip()[:64])

# ---------------------------------------------------------------- conferencia
if alvo and Path(alvo).is_dir():
    print()
    linha("=")
    print("4. CONFERENCIA DA REMESSA (como o pipeline julga)")
    linha("=")
    try:
        docs = []
        for _, itens in _separar_por_tipo(arquivos).items():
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
