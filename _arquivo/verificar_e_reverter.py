import ast, shutil
from datetime import datetime
from pathlib import Path

alvo = Path("main.py")

def analisar(caminho):
    t = caminho.read_text(encoding="utf-8-sig", errors="replace")
    i = {"sintaxe": "ok",
         "sel": "Pasta de leitura" in t,
         "multi": "Pastas de leitura" in t,
         "com": 'e["item"]' in t,
         "anexos": 'e.get("anexos")' in t}
    try:
        ast.parse(t)
    except SyntaxError as e:
        i["sintaxe"] = "QUEBRADA L%s: %s" % (e.lineno, e.msg)
    i["bom"] = (i["sintaxe"] == "ok" and i["sel"]
                and not i["multi"] and not i["com"])
    return i

print("=== main.py (estado atual) ===")
atual = analisar(alvo)
for k in ("sintaxe", "sel", "multi", "com", "anexos", "bom"):
    print("  %-9s %s" % (k + ":", atual[k]))

print()
print("=== backups encontrados ===")
linhas = []
for f in sorted(Path(".").glob("main*.bak"),
                key=lambda p: p.stat().st_mtime, reverse=True):
    i = analisar(f)
    quando = datetime.fromtimestamp(f.stat().st_mtime).strftime("%d/%m %H:%M")
    linhas.append((f, i))
    print("  %-30s %s  sint=%-6s sel=%-5s multi=%-5s com=%-5s bom=%s" % (
        f.name, quando, i["sintaxe"][:6], i["sel"], i["multi"],
        i["com"], i["bom"]))

if atual["bom"]:
    print()
    print("NADA A REVERTER: main.py ja esta no estado que estava lendo.")
    raise SystemExit(0)

bons = [f for f, i in linhas if i["bom"]]
if not bons:
    print()
    print("Nenhum backup no estado bom. main.py NAO foi alterado agora.")
    raise SystemExit(1)

escolhido = bons[0]
print()
print("restaurando de:", escolhido.name)
shutil.copy2(escolhido, alvo)
d = analisar(alvo)
print("main.py restaurado. sintaxe:", d["sintaxe"], "| bom:", d["bom"])
