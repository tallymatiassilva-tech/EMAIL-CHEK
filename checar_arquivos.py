import ast
from pathlib import Path

for nome in ("main.py", "outlook_reader.py", "pipeline.py",
             "database.py", "config.py"):
    p = Path(nome)
    if not p.is_file():
        print("%-20s AUSENTE" % nome)
        continue
    try:
        ast.parse(p.read_text(encoding="utf-8-sig"))
        print("%-20s sintaxe ok" % nome)
    except SyntaxError as e:
        print("%-20s QUEBRADA L%s: %s" % (nome, e.lineno, e.msg))

t = Path("outlook_reader.py").read_text(encoding="utf-8-sig")
print()
print("--- outlook_reader.py ---")
for f in ("listar_pastas", "escolher_pasta", "validar_pasta_destino",
          "listar_emails_reembolso", "listar_emails_recursivo",
          "coletar_todos", "OutlookIndisponivel"):
    print("  %-26s %s" % (f, "ok" if f in t else "FALTANDO"))
print("  guarda objeto COM:", '"item": item' in t)
print("  conta anexos na listagem:", "_contar_anexos_item" in t)
