# verificar_limpeza.py — SOMENTE LEITURA
import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
LIXEIRA = RAIZ / "_lixeira"

ESPERADOS = [
    "app",
    "backup",
    "conciliation_engine",
    "config",
    "dashboard",
    "database",
    "document_classifier",
    "excel_reader",
    "export_excel",
    "layout_cache",
    "log_manager",
    "main",
    "menu_console",
    "ocr_engine",
    "outlook_reader",
    "pdf_reader",
    "persistence",
    "pipeline",
    "reprocessar",
    "reprocessar_fila",
    "resolver_fila",
    "resolver_revisao",
    "tela_revisar",
    "utils",
    "ver_fila",
    "ver_layouts",
]

existentes = {p.stem for p in RAIZ.glob("*.py")}
faltando = [n for n in ESPERADOS if n not in existentes]

print("=== 1. MODULOS DO APP ===")
if faltando:
    print(f"  FALTANDO ({len(faltando)}): {', '.join(faltando)}")
    print("  -> restaurar da _lixeira")
else:
    print(f"  OK: os {len(ESPERADOS)} modulos estao presentes")

print("\n=== 2. SINTAXE ===")
erros = []
for nome in ESPERADOS:
    p = RAIZ / f"{nome}.py"
    if not p.exists():
        continue
    try:
        compile(p.read_text(encoding="utf-8", errors="ignore"), str(p), "exec")
    except SyntaxError as e:
        erros.append(f"{p.name} linha {e.lineno}: {e.msg}")
if erros:
    for e in erros:
        print(f"  ERRO: {e}")
else:
    print("  OK: todos compilam sem erro")

print("\n=== 3. IMPORTS INTERNOS ===")
quebrados = []
for nome in ESPERADOS:
    p = RAIZ / f"{nome}.py"
    if not p.exists():
        continue
    try:
        arvore = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        continue
    for no in ast.walk(arvore):
        alvos = []
        if isinstance(no, ast.Import):
            alvos = [a.name.split(".")[0] for a in no.names]
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            alvos = [no.module.split(".")[0]]
        for alvo in alvos:
            if alvo in ESPERADOS and alvo not in existentes:
                quebrados.append(f"{p.name} -> {alvo}")
if quebrados:
    for q in quebrados:
        print(f"  QUEBRADO: {q}")
else:
    print("  OK: nenhum import aponta para modulo ausente")

print("\n=== 4. LIXEIRA ===")
if not LIXEIRA.exists():
    print("  _lixeira nao existe (talvez ja tenha sido esvaziada)")
else:
    pastas = sorted(p for p in LIXEIRA.iterdir() if p.is_dir())
    for pasta in pastas:
        arquivos = list(pasta.rglob("*"))
        arquivos = [a for a in arquivos if a.is_file()]
        total = sum(a.stat().st_size for a in arquivos)
        print(f"  {pasta.name}: {len(arquivos)} arquivos, {total / 1024:.1f} KB")

print("\n=== 5. BANCO NA RAIZ ===")
for p in sorted(RAIZ.glob("*.db*")):
    t = p.stat().st_size
    aviso = "  <-- VAZIO, conferir no config.py" if t == 0 else ""
    print(f"  {t:>10} bytes  {p.name}{aviso}")
