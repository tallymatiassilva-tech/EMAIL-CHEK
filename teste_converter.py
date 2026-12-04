import ast, pathlib

src = pathlib.Path("main.py").read_text(encoding="utf-8")
arvore = ast.parse(src)
no = next(n for n in arvore.body
          if isinstance(n, ast.FunctionDef) and n.name == "_converter")

mod = ast.Module(body=[no], type_ignores=[])
ns = {}
exec(compile(ast.fix_missing_locations(mod), "<converter>", "exec"), ns)
c = ns["_converter"]

casos = [
    ("28.47", 28.47),
    ("28,47", 28.47),
    ("1.234,56", 1234.56),
    ("1234.56", 1234.56),
    ("R$ 28,47", 28.47),
    ("", ""),
]
for entrada, esperado in casos:
    obtido = c("valor_guia", entrada)
    marca = "ok " if obtido == esperado else "ERRO"
    print(f"  {marca} {entrada!r:>12} -> {obtido!r} (esperado {esperado!r})")
