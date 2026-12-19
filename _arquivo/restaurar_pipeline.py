from pathlib import Path
import ast

bak = Path("pipeline_antes_historico.py.bak")
alvo = Path("pipeline.py")

if not bak.exists():
    raise SystemExit("ABORTADO: backup nao encontrado.")

texto = bak.read_text(encoding="utf-8")
if "_estado_existente" in texto:
    raise SystemExit("ABORTADO: o backup ja contem o patch. Nao restaurar.")
if "_dias_entre_datas" not in texto:
    raise SystemExit("ABORTADO: o backup nao tem a correcao de dias. Nao restaurar.")

ast.parse(texto)
alvo.write_bytes(bak.read_bytes())
print("pipeline.py restaurado: com _dias_entre_datas, sem _estado_existente.")
