"""A quarentena e realmente invisivel para o pipeline?

1. documentos_da_pasta ignora subpasta? (carga_v5 e pipeline)
2. PAGAMENTO_AGRUPADO ja e usado em alguma remessa?
3. O que a remessa vai ter depois da separacao.
"""
import inspect
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO, Status

print("=" * 70)
print("1. LEITURA DE PASTA IGNORA SUBPASTA?")
print("=" * 70)
for nome_mod in ("carga_v5", "pipeline"):
    try:
        mod = __import__(nome_mod)
    except Exception as e:
        print("  %-10s nao importou: %s" % (nome_mod, e))
        continue
    fn = getattr(mod, "documentos_da_pasta", None)
    if fn is None:
        print("  %-10s sem documentos_da_pasta" % nome_mod)
        continue
    src = inspect.getsource(fn)
    print("  %s:" % nome_mod)
    for l in src.splitlines():
        b = l.strip()
        if any(k in b for k in ("iterdir", "is_file", "glob", "rglob", "walk")):
            print("     %s" % b[:70])
    risco = "rglob" in src or "walk" in src
    print("     -> le subpasta?", "SIM (risco)" if risco else "nao")

print()
print("=" * 70)
print("2. PAGAMENTO_AGRUPADO JA E USADO?")
print("=" * 70)
with db.cursor() as cur:
    cur.execute("SELECT status, COUNT(*) AS n FROM reembolsos GROUP BY status "
                "ORDER BY n DESC")
    for r in cur.fetchall():
        marca = "  <- agrupado" if r["status"] == Status.AGRUPADO else ""
        print("  %-28s %4d%s" % (r["status"], r["n"], marca))

print()
print("=" * 70)
print("3. ESTADO ATUAL DA REMESSA")
print("=" * 70)
reg = db.buscar_por_remessa("18249200615464") or {}
print("  status            :", reg.get("status"))
print("  valor_guia        :", reg.get("valor_guia"))
print("  valor_pago_jadlog :", reg.get("valor_pago_jadlog"))
print("  comp_jadlog       :", Path(reg.get("caminho_comp_jadlog") or "").name)
print("  no lote           :", end=" ")
with db.cursor() as cur:
    cur.execute("SELECT COUNT(*) AS n FROM lote_remessas WHERE numero_remessa=?",
                ("18249200615464",))
    print(cur.fetchone()["n"] > 0)

print()
print("=" * 70)
print("4. O QUE O DASHBOARD ESPERA DOS STATUS")
print("=" * 70)
for arq in ("dashboard.py", "export_excel.py"):
    p = Path(arq)
    if not p.is_file():
        continue
    for i, l in enumerate(p.read_text(encoding="utf-8-sig",
                                      errors="ignore").splitlines(), 1):
        if "AGRUPADO" in l or "PAGAMENTO_AGRUPADO" in l:
            print("  %-16s L%-5d %s" % (arq, i, l.strip()[:64]))
