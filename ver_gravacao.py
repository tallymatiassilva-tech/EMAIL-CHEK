"""Mostra gravar(), do_banco() e o botao Gravar. Somente leitura.

PRECISO SABER
  1. gravar() reescreve a aba inteira ou casa por chave?
  2. do_banco() devolve df ou (df, chave)?
  3. como o botao Gravar de telas/baixas.py chama o UPDATE?
  4. de onde vem a credencial?
  5. o template do criar_tela.py tem ponto de hook?
"""
import ast
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def linha(c="="):
    print(c * 74)


def fonte(txt, nome):
    try:
        arvore = ast.parse(txt)
    except SyntaxError as e:
        return "  ERRO de sintaxe linha %s: %s" % (e.lineno, e.msg)
    for n in arvore.body:
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            seg = ast.get_source_segment(txt, n) or ""
            return "  linha %d-%d\n%s" % (
                n.lineno, n.end_lineno,
                "\n".join("  | " + l for l in seg.splitlines()))
    return "  nao encontrada"


# ---------------------------------------------------------------- planilha
p = Path("planilha_drive.py")
print()
linha()
print("1. planilha_drive.py")
linha()
if p.is_file():
    txt = p.read_text(encoding="utf-8-sig")
    for nome in ("gravar", "do_banco", "_download_xlsx"):
        print()
        print("  --- def %s ---" % nome)
        print(fonte(txt, nome))

    print()
    print("  --- credencial ---")
    for padrao, desc in [
        (r"st\.secrets", "Streamlit secrets"),
        (r"os\.environ|getenv", "variavel de ambiente"),
        (r"\.json", "arquivo json"),
        (r"service_account", "service account"),
        (r"gspread", "gspread"),
        (r"googleapiclient|build\(", "google api client"),
        (r"to_excel|ExcelWriter", "pandas excel"),
        (r"values\.update|batch_update|append_row|update_cell", "escrita direta"),
    ]:
        achados = [k + 1 for k, l in enumerate(txt.splitlines())
                   if re.search(padrao, l)]
        print("     %-30s %s" % (desc, achados[:8] or "nao"))

    tent = re.search(r"^ABA_PADRAO\s*=\s*(.+)$", txt, re.M)
    print("     ABA_PADRAO = %s" % (tent.group(1).strip() if tent else "?"))
else:
    print("  ausente")

# ---------------------------------------------------------------- baixas
print()
linha()
print("2. telas/baixas.py  (o botao Gravar)")
linha()
b = Path("telas") / "baixas.py"
if b.is_file():
    txt = b.read_text(encoding="utf-8-sig")
    print("  %d linhas" % len(txt.splitlines()))
    for k, l in enumerate(txt.splitlines(), 1):
        if re.search(r"button|Gravar|UPDATE|def |commit|success|st\.r", l):
            print("  %4d | %s" % (k, l.strip()[:96]))
else:
    print("  ausente")

# ---------------------------------------------------------------- template
print()
linha()
print("3. criar_tela.py  (template: onde o botao nasce)")
linha()
c = Path("criar_tela.py")
if c.is_file():
    txt = c.read_text(encoding="utf-8-sig")
    for k, l in enumerate(txt.splitlines(), 1):
        if re.search(r"Gravar|UPDATE|def _gerar|TEMPLATE|apos|hook|st\.button", l):
            print("  %4d | %s" % (k, l.strip()[:96]))
else:
    print("  ausente")

# ---------------------------------------------------------------- export
print()
linha()
print("4. export_excel.exportar()")
linha()
e = Path("export_excel.py")
if e.is_file():
    print(fonte(e.read_text(encoding="utf-8-sig"), "exportar"))

print()
print("fim. nada foi alterado.")
