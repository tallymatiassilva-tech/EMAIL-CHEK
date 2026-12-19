"""Diagnostico do visualizador. Somente leitura: nao grava nada."""
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

def cab(t):
    print()
    print("=" * 74)
    print(t)
    print("=" * 74)

cab("1. ARQUIVOS")
for n in ("main.py", "app.py", "tela_revisar.py", "visualizador.py"):
    p = Path(n)
    if p.is_file():
        s = p.stat()
        print("  %-18s %6d bytes  %s" % (
            n, s.st_size,
            datetime.fromtimestamp(s.st_mtime).strftime("%d/%m/%Y %H:%M:%S")))
    else:
        print("  %-18s AUSENTE" % n)

cab("2. VERSAO DO visualizador.py")
v = Path("visualizador.py")
if not v.is_file():
    print("  AUSENTE")
else:
    t = v.read_text(encoding="utf-8-sig")
    print("  usa _registro()           : %s" % ("sim" if "_registro(" in t else "nao"))
    print("  usa with db.cursor()      : %s" % ("sim" if "with db.cursor()" in t else "nao"))
    print("  chama db.consultar(sql    : %s" % ("sim" if "db.consultar(sql" in t else "nao"))
    print("  tem mostrar_documentos    : %s" % ("sim" if "def mostrar_documentos" in t else "nao"))
    if "db.consultar(sql" in t:
        print()
        print("  ATENCAO: versao quebrada. database.consultar nao existe.")

cab("3. BLOCO NO main.py")
m = Path("main.py")
if not m.is_file():
    sys.exit("  main.py ausente")

linhas = m.read_text(encoding="utf-8-sig").splitlines()
defs = [l.strip() for l in linhas if re.match(r"^def\s+\w+\(", l)]
print("  total de funcoes: %d" % len(defs))
print("  defs de _detalhe: %d%s" % (
    sum(1 for d in defs if d.startswith("def _detalhe")),
    "   <<< DUPLICADO" if sum(1 for d in defs if d.startswith("def _detalhe")) > 1 else ""))

ocorr = [k for k, l in enumerate(linhas) if "mostrar_documentos(" in l]
print("  chamadas de mostrar_documentos: %d" % len(ocorr))

for k in ocorr:
    dono, dk = "?", 0
    for j in range(k, -1, -1):
        if re.match(r"^def\s+\w+\(", linhas[j]):
            dono, dk = linhas[j].strip(), j + 1
            break
    print()
    print("  linha %d: %s" % (k + 1, linhas[k].strip()[:78]))
    print("    dentro de: %s (linha %d)" % (dono, dk))
    print("    indentacao: %d espacos" % (len(linhas[k]) - len(linhas[k].lstrip())))

if not ocorr:
    print()
    print("  NENHUM bloco no main.py - a tela volta ao formato antigo.")

cab("4. CORPO DE _detalhe")
ini = next((k for k, l in enumerate(linhas) if re.match(r"^def _detalhe\(", l)), None)
if ini is None:
    print("  nao encontrado")
else:
    fim = next((k for k in range(ini + 1, len(linhas))
                if re.match(r"^def\s+\w+\(", linhas[k])), len(linhas))
    print("  linhas %d-%d  (%d linhas)" % (ini + 1, fim, fim - ini))
    print()
    for k in range(ini, fim):
        print("  %4d | %s" % (k + 1, linhas[k][:92]))

cab("5. BANCO E ARQUIVOS")
try:
    import database as db
    with db.cursor() as cur:
        cur.execute(
            "SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
            "caminho_comp_cliente FROM reembolsos "
            "WHERE caminho_comp_cliente IS NOT NULL "
            "AND TRIM(caminho_comp_cliente) <> '' LIMIT 1")
        linha = cur.fetchone()
    if linha is None:
        print("  nenhuma remessa com comprovante do cliente")
    else:
        d = dict(linha)
        print("  remessa de teste: %s" % d.get("numero_remessa"))
        for c in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
            val = d.get(c)
            if not val:
                print("    %-22s vazio" % c)
                continue
            p = Path(val)
            print("    %-22s %-11s %s" % (
                c, "existe" if p.is_file() else "NAO EXISTE", p.name))
except Exception as e:
    print("  falha ao consultar: %s" % e)

cab("6. PyMuPDF")
try:
    import fitz
    print("  PyMuPDF disponivel")
except ImportError:
    print("  PyMuPDF AUSENTE")
    sys.exit(0)

alvo = None
try:
    import database as db
    with db.cursor() as cur:
        cur.execute("SELECT caminho_comp_cliente FROM reembolsos "
                    "WHERE caminho_comp_cliente LIKE '%.pdf%' LIMIT 1")
        r = cur.fetchone()
        alvo = r[0] if r else None
except Exception:
    pass

if not alvo:
    print("  nenhum PDF no banco para testar")
elif not Path(alvo).is_file():
    print("  caminho no banco NAO existe no disco: %s" % Path(alvo).name)
else:
    try:
        doc = fitz.open(alvo)
        png = doc[0].get_pixmap(dpi=140).tobytes("png")
        print("  %s: %d pagina(s), pagina 1 = %d KB" % (
            Path(alvo).name, doc.page_count, len(png) // 1024))
        doc.close()
    except Exception as e:
        print("  falha ao renderizar: %s" % e)
