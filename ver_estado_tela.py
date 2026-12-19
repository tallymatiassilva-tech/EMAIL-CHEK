"""Estado atual da tela. Somente leitura, nao altera nada."""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

RAIZ = Path(".")

def linha(c="="):
    print(c * 74)

print()
linha()
print("1. ARQUIVOS")
linha()
alvos = ["main.py", "app.py", "visualizador.py", "ao_vivo.py",
         "registro.py", "planilha_drive.py", "criar_tela.py"]
for nome in alvos:
    p = RAIZ / nome
    if p.is_file():
        st = p.stat()
        print("  %-20s %8d bytes   %s" % (
            nome, st.st_size,
            __import__("datetime").datetime.fromtimestamp(
                st.st_mtime).strftime("%d/%m/%Y %H:%M:%S")))
    else:
        print("  %-20s ausente" % nome)

tp = RAIZ / "telas"
print("  telas/               %s" % (
    "existe: " + ", ".join(sorted(x.name for x in tp.iterdir()))
    if tp.is_dir() else "ausente"))

print()
linha()
print("2. BACKUPS (para reverter)")
linha()
baks = sorted(RAIZ.glob("main.py.bak_*")) + sorted(RAIZ.glob("*.db.bak_*"))
if not baks:
    print("  nenhum")
for b in baks:
    print("  %-46s %s" % (
        b.name,
        __import__("datetime").datetime.fromtimestamp(
            b.stat().st_mtime).strftime("%d/%m %H:%M:%S")))

for arquivo in ("main.py", "app.py"):
    p = RAIZ / arquivo
    if not p.is_file():
        continue
    print()
    linha()
    print("3. MARCADORES EM %s" % arquivo)
    linha()
    texto = p.read_text(encoding="utf-8-sig")
    marcas = [
        ("# >>> telas geradas", "extensao do criar_tela"),
        ("painel_ao_vivo(", "painel ao vivo"),
        ("controle_baixa(", "controle de baixa"),
        ("tela_planilha(", "planilha no Drive"),
        ("mostrar_documentos(", "documentos da remessa"),
        ("_texto_pdfs(remessa)", "texto dos PDFs no rodape"),
        ("st.sidebar.radio(", "roteador por radio na sidebar"),
        ("st.tabs(", "abas"),
    ]
    for marca, desc in marcas:
        n = texto.count(marca)
        print("  %-28s %-30s %s" % (
            marca.strip()[:28], desc, "sim (%d)" % n if n else "nao"))

    print()
    linha()
    print("4. ORDEM DOS ELEMENTOS EM _detalhe (%s)" % arquivo)
    linha()
    linhas = texto.splitlines()
    ini = next((k for k, l in enumerate(linhas)
                if l.startswith("def _detalhe(")), None)
    if ini is None:
        print("  _detalhe nao encontrado")
    else:
        fim = len(linhas)
        for k in range(ini + 1, len(linhas)):
            if re.match(r"^def \w+\(", linhas[k]):
                fim = k
                break
        print("  linhas %d-%d" % (ini + 1, fim))
        for k in range(ini, fim):
            s = linhas[k].strip()
            if not s or s.startswith("#"):
                continue
            ind = len(linhas[k]) - len(linhas[k].lstrip())
            if ind <= 8 and (s.startswith("st.") or s.startswith("_")
                             or "import" in s):
                print("  %4d | %s%s" % (k + 1, "  " * (ind // 4), s[:62]))

    print()
    linha()
    print("5. FUNCOES DE ROTEAMENTO (%s)" % arquivo)
    linha()
    for k, l in enumerate(linhas):
        if re.match(r"^def \w+\(", l):
            if any(t in l for t in ("tela", "main", "render", "_app")):
                print("  %4d | %s" % (k + 1, l.strip()[:70]))

print()
linha()
print("6. VISUALIZADOR")
linha()
v = RAIZ / "visualizador.py"
if v.is_file():
    t = v.read_text(encoding="utf-8-sig")
    print("  abas internas (Documento/Texto): %s"
          % ("sim" if "Texto do arquivo" in t else "nao"))
    print("  parametro abas                  : %s"
          % ("sim" if "abas=True" in t else "nao"))
    print("  colunas=3 na assinatura         : %s"
          % ("sim" if "colunas=3" in t else "nao"))
else:
    print("  ausente")

print()
print("fim. nada foi alterado.")
