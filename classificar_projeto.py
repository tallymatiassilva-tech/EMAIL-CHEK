# classificar_projeto.py — SOMENTE LEITURA. Nao move, nao apaga, nao altera nada.
import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
ENTRADAS = ["app.py", "main.py", "menu_console.py"]

locais = {p.stem: p for p in RAIZ.glob("*.py")}


def imports_de(caminho):
    try:
        codigo = caminho.read_text(encoding="utf-8", errors="ignore")
        arvore = ast.parse(codigo)
    except SyntaxError as e:
        print(f"  AVISO: nao consegui ler {caminho.name}: {e}")
        return set()
    nomes = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for alias in no.names:
                nomes.add(alias.name.split(".")[0])
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            nomes.add(no.module.split(".")[0])
    return nomes


alcancados = set()
fila = [RAIZ / e for e in ENTRADAS if (RAIZ / e).exists()]
if not fila:
    raise SystemExit("Nenhum ponto de entrada encontrado.")

while fila:
    atual = fila.pop()
    if atual.stem in alcancados:
        continue
    alcancados.add(atual.stem)
    for nome in imports_de(atual):
        alvo = locais.get(nome)
        if alvo:
            fila.append(alvo)

todos_py = sorted(locais.values(), key=lambda p: p.name.lower())
usados = [p for p in todos_py if p.stem in alcancados]
nao_usados = [p for p in todos_py if p.stem not in alcancados]


def kb(n):
    return f"{n / 1024:7.1f} KB"


print(f"Python na raiz: {len(todos_py)}")
print(f"Alcancados pelo app: {len(usados)}")
print(f"Fora da arvore de imports: {len(nao_usados)}\n")

print("=== ALCANCADOS (manter) ===")
for p in usados:
    print(f"  {kb(p.stat().st_size)}  {p.name}")

print("\n=== FORA DA ARVORE DE IMPORTS ===")
for p in nao_usados:
    print(f"  {kb(p.stat().st_size)}  {p.name}")

total = sum(p.stat().st_size for p in nao_usados)
print(f"\nSoma dos nao alcancados: {total / 1024:.1f} KB\n")

print("=== OUTROS (nao .py) ===")
for p in sorted(RAIZ.iterdir()):
    if p.is_file() and p.suffix.lower() != ".py":
        print(f"  {kb(p.stat().st_size)}  {p.name}")

print("\n=== ATENCAO: arquivos vazios ===")
vazios = [p for p in RAIZ.iterdir() if p.is_file() and p.stat().st_size == 0]
for p in vazios:
    print(f"  {p.name}")
if not vazios:
    print("  nenhum na raiz")

print("\n=== ATENCAO: bancos na raiz ===")
for p in sorted(RAIZ.glob("*.db*")):
    print(f"  {kb(p.stat().st_size)}  {p.name}")
