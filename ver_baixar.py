import ast
from pathlib import Path
src = Path("outlook_reader.py").read_text(encoding="utf-8-sig")
alvos = {"_salvar_anexos", "_coletar_itens_pasta", "processar_email",
         "coletar_todos", "_obter_outlook", "_resetar_outlook", "_conectar"}
linhas = src.splitlines()
for no in ast.parse(src).body:
    if isinstance(no, ast.FunctionDef) and no.name in alvos:
        print("\n".join(linhas[no.lineno-1:no.end_lineno]))
        print("-" * 60)
