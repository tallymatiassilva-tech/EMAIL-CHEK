import ast, shutil
from pathlib import Path

def perfil(p):
    t = p.read_text(encoding="utf-8-sig", errors="replace")
    try:
        ast.parse(t); sint = "ok"
    except SyntaxError as e:
        sint = "QUEBRADA L%s" % e.lineno
    return {"sintaxe": sint,
            "novo": "_contar_anexos_item" in t,
            "com": '"item": item' in t}

print("=== candidatos ===")
cands = []
for nome in ("outlook_reader_novo.py", "outlook_reader_antes_v2.bak"):
    p = Path(nome)
    if p.is_file():
        cands.append(p)
for p in sorted(Path(".").glob("outlook_reader*.bak")):
    if p not in cands:
        cands.append(p)

bons = []
for p in cands:
    i = perfil(p)
    ok = i["sintaxe"] == "ok" and i["novo"] and not i["com"]
    print("%-40s sint=%-12s novo=%-5s com=%-5s %s" % (
        p.name, i["sintaxe"], i["novo"], i["com"], "<- BOM" if ok else ""))
    if ok:
        bons.append(p)

alvo = Path("outlook_reader.py")
a = perfil(alvo)
print()
print("atual outlook_reader.py: novo=%s com=%s sintaxe=%s" % (
    a["novo"], a["com"], a["sintaxe"]))

if not bons:
    print()
    print("NENHUM arquivo bom. outlook_reader.py NAO foi alterado.")
    raise SystemExit(1)

fonte = bons[0]
print()
print("restaurando de:", fonte.name)
shutil.copy2(alvo, "outlook_reader_antes_restauro.py.bak")
shutil.copy2(fonte, alvo)
d = perfil(alvo)
print("outlook_reader.py -> novo:", d["novo"], "| guarda COM:", d["com"],
      "| sintaxe:", d["sintaxe"])
