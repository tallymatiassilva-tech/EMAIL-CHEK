"""Mostra se a baixa chega ao Excel e ao Google Sheets. Somente leitura."""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BAIXA = ("baixa_em", "baixa_protocolo", "baixa_obs", "baixa")


def linha(c="="):
    print(c * 74)


for nome in ("export_excel.py", "planilha_drive.py"):
    p = Path(nome)
    print()
    linha()
    print(nome, "|", "existe" if p.is_file() else "AUSENTE")
    linha()
    if not p.is_file():
        continue
    txt = p.read_text(encoding="utf-8-sig")

    print("  1) colunas de baixa mencionadas:")
    for c in BAIXA:
        n = txt.count(c)
        print("     %-18s %s" % (c, "sim (%d)" % n if n else "NAO"))

    print("  2) como as colunas sao obtidas:")
    for padrao, desc in [
        (r"SELECT\s+\*", "SELECT * (traz tudo, inclusive baixa)"),
        (r"vw_reembolsos", "le a view vw_reembolsos"),
        (r"COLUNAS\s*=", "lista fixa COLUNAS"),
        (r"df\.columns", "usa df.columns"),
    ]:
        achados = [k + 1 for k, l in enumerate(txt.splitlines())
                   if re.search(padrao, l, re.I)]
        print("     %-42s %s" % (desc, achados[:6] or "nao"))

    print("  3) como grava no Drive:")
    for padrao, desc in [
        (r"batch_update|values\.update|spreadsheets\.values", "escreve celula a celula"),
        (r"upload|MediaFileUpload|files\(\)\.create", "envia o arquivo inteiro"),
        (r"to_excel|ExcelWriter|\.xlsx", "gera .xlsx"),
        (r"credencial|credentials|service_account|token\.json", "usa credencial"),
    ]:
        achados = [k + 1 for k, l in enumerate(txt.splitlines())
                   if re.search(padrao, l, re.I)]
        print("     %-42s %s" % (desc, achados[:6] or "nao"))

    print("  4) funcoes principais:")
    for l in txt.splitlines():
        if re.match(r"^def \w+\(", l):
            print("     %s" % l.strip()[:74])

print()
linha()
print("ARQUIVOS DE CREDENCIAL")
linha()
achou = False
for padrao in ("*.json", "credenciais*", "*service*account*"):
    for f in Path(".").glob(padrao):
        if f.is_file() and f.stat().st_size < 200000:
            print("  %-46s %d bytes" % (f.name, f.stat().st_size))
            achou = True
if not achou:
    print("  nenhum .json na raiz")

print()
print("fim. nada foi alterado.")
