import py_compile, re, shutil, sys
from pathlib import Path

novo = Path("outlook_reader_novo.py")
alvo = Path("outlook_reader.py")
main = Path("main.py")

if not novo.is_file():
    sys.exit("ABORTADO: salve o arquivo como outlook_reader_novo.py nesta pasta.")
if not alvo.is_file() or not main.is_file():
    sys.exit("ABORTADO: outlook_reader.py ou main.py nao esta nesta pasta.")

try:
    py_compile.compile(str(novo), doraise=True)
except py_compile.PyCompileError as e:
    sys.exit("ABORTADO: o arquivo novo tem erro de sintaxe.\n" + str(e))

texto = novo.read_text(encoding="utf-8")
faltando = [n for n in (
    "def listar_pastas", "def escolher_pasta", "def validar_pasta_destino",
    "def listar_emails_reembolso", "def listar_emails_recursivo",
    "def processar_email", "def coletar_todos", "class OutlookIndisponivel",
) if n not in texto]
if faltando:
    sys.exit("ABORTADO: funcoes ausentes no arquivo novo: " + ", ".join(faltando))
if '"item": item' in texto:
    sys.exit("ABORTADO: o arquivo novo ainda guarda objeto COM.")

shutil.copy2(alvo, "outlook_reader_antes_v2.bak")
shutil.copy2(novo, alvo)
print("outlook_reader.py substituido")
print("backup: outlook_reader_antes_v2.bak")

raw = main.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

ANTES_1 = '''    total_anexos = 0
    ja_processados = 0
    for lista in por_remessa.values():
        for e in lista:
            try:
                total_anexos += e["item"].Attachments.Count
            except Exception:
                pass
            if db.email_ja_processado(e["entry_id"]):
                ja_processados += 1'''

DEPOIS_1 = '''    total_anexos = sum(max(int(e.get("anexos") or 0), 0) for e in emails)
    ja_processados = sum(
        1 for e in emails if db.email_ja_processado(e["entry_id"])
    )'''

ANTES_2 = '            "Anexos": sum(e["item"].Attachments.Count for e in l),'
DEPOIS_2 = '            "Anexos": sum(\n                max(int(e.get("anexos") or 0), 0) for e in l\n            ),'

for nome, antes, depois in (
    ("contagem da previa", ANTES_1, DEPOIS_1),
    ("coluna Anexos da tabela", ANTES_2, DEPOIS_2),
):
    if depois.split("\n")[0].strip() and ANTES_1 not in src and antes in src:
        pass
    n = src.count(antes)
    if n != 1:
        sys.exit("ABORTADO: trecho '%s' encontrado %d vez(es). Nada alterado."
                 % (nome, n))
    src = src.replace(antes, depois)
    print("corrigido:", nome)

if 'e["item"]' in src:
    for linha in src.splitlines():
        if 'e["item"]' in linha:
            print("  ainda usa item COM:", linha.strip())

import ast
ast.parse(src)
shutil.copy2(main, "main_antes_remover_item.bak")
main.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("main.py corrigido")
print("backup: main_antes_remover_item.bak")
