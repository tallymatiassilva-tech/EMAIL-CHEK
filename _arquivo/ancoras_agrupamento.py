"""Mostra as ancoras para escrever a regra de pagamento agrupado."""
from pathlib import Path

for arquivo in ("conciliation_engine.py", "database.py", "persistence.py"):
    p = Path(arquivo)
    print("=" * 74)
    print(arquivo)
    print("=" * 74)
    if not p.is_file():
        print("  nao encontrado")
        print()
        continue

    txt = p.read_text(encoding="utf-8-sig", errors="ignore")
    linhas = txt.splitlines()
    print("  linhas:", len(linhas))

    print()
    print("  funcoes:")
    for i, l in enumerate(linhas, 1):
        if l.startswith("def "):
            print("    L%-5d %s" % (i, l.strip()[:100]))

    print()
    print("  ocorrencias de agrupado / PAGAMENTO_AGRUPADO / status:")
    achou = False
    for i, l in enumerate(linhas, 1):
        b = l.lower()
        if "agrupad" in b or "pagamento_agrupado" in b or "status =" in b:
            print("    L%-5d %s" % (i, l.strip()[:100]))
            achou = True
    if not achou:
        print("    nenhuma")
    print()
