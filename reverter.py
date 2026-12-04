import shutil
from pathlib import Path

alvo = Path("outlook_reader.py")
ordem = [
    "outlook_reader_antes.py.bak",
    "outlook_reader_antes_msg.py.bak",
    "outlook_reader_antes_erros.py.bak",
    "outlook_reader_antes_guard.py.bak",
    "outlook_reader_antes_acentos.py.bak",
]

print("backups:")
for n in ordem:
    p = Path(n)
    print("  ", n, "->", "OK" if p.is_file() else "nao existe")

origem = None
for n in ordem:
    p = Path(n)
    if p.is_file():
        t = p.read_text(encoding="utf-8-sig")
        if "_guardrail" not in t:
            origem = p
            break

if origem is None:
    raise SystemExit("ABORTADO: nenhum backup limpo encontrado. Nao mexi em nada.")

if alvo.is_file():
    shutil.copy2(alvo, "outlook_reader_com_patches.bak")

shutil.copy2(origem, alvo)
novo = alvo.read_text(encoding="utf-8-sig")
compile(novo, "outlook_reader.py", "exec")

print()
print("restaurado de:", origem.name)
print("guardrail:", "AINDA PRESENTE" if "_guardrail" in novo else "removido")
print("linhas:", len(novo.splitlines()))
print("compila: OK")
print("mensagem da conexao:", "original" if "conectar ao Outlook: {e}" in novo else "alterada")
