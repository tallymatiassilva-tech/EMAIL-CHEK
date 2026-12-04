"""Como a planilha em lote e tratada hoje, e como o e-mail vira remessa."""
import re
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

print("=" * 72)
print("1. PLANILHAS NAS PASTAS")
print("=" * 72)
por_nome = {}
total = 0
for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if f.is_file() and f.suffix.lower() in (".xlsx", ".xls", ".csv"):
            total += 1
            por_nome.setdefault(f.name.lower(), []).append(pasta.name)
print("  total:", total, "| nomes distintos:", len(por_nome))
for nome, pastas in sorted(por_nome.items(), key=lambda kv: -len(kv[1]))[:8]:
    print("    %-44s %2d pasta(s)" % (nome[:44], len(pastas)))

print()
print("=" * 72)
print("2. QUEM LE PLANILHA NO CODIGO")
print("=" * 72)
achou = False
for arq in sorted(Path(".").glob("*.py")):
    if arq.name.startswith(("patch_", "ver_", "raiox", "auditar", "ler_",
                            "classificar_", "diagnos", "preencher_")):
        continue
    try:
        linhas = arq.read_text(encoding="utf-8-sig",
                               errors="ignore").splitlines()
    except OSError:
        continue
    for i, l in enumerate(linhas, 1):
        b = l.strip()
        if not b or b.startswith("#"):
            continue
        if re.search(r"openpyxl|read_excel|load_workbook|pandas|"
                     r"PLANILHA|xlsx", b, re.I):
            achou = True
            print("  %-18s L%-5d %s" % (arq.name, i, b[:70]))
if not achou:
    print("  nenhum modulo le planilha")

print()
print("=" * 72)
print("3. COMO O E-MAIL VIRA REMESSA")
print("=" * 72)
for nome in ("coletar.py", "outlook_reader.py"):
    arq = Path(nome)
    if not arq.is_file():
        continue
    linhas = arq.read_text(encoding="utf-8-sig",
                           errors="ignore").splitlines()
    for i, l in enumerate(linhas, 1):
        if re.search(r"achados|achar_remessa|extrair_remessa|remessa\s*=", l):
            print("  %-18s L%-5d %s" % (nome, i, l.strip()[:66]))
