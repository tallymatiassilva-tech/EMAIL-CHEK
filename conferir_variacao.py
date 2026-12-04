"""Confere a variacao contra o backup e valida o status REVISAO_MANUAL.

1. Acha o backup mais recente gravado pelo reprocessar_seguro.
2. Compara linha por linha: status e valor_reembolso_cliente.
3. Soma as diferencas e lista cada linha alterada, com antes e depois.
4. Verifica se REVISAO_MANUAL esta em STATUS_EM_REVISAO.

Somente leitura.
"""
import sqlite3
from collections import Counter
from pathlib import Path

import config
import database as db


def num(v):
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def ultimo_backup():
    pasta = Path("backups")
    if not pasta.is_dir():
        return None
    arquivos = sorted(
        (p for p in pasta.glob("*.db")),
        key=lambda p: p.stat().st_mtime,
    )
    return arquivos[-1] if arquivos else None


bk = ultimo_backup()
if bk is None:
    raise SystemExit("ABORTADO: nenhum backup em backups/")

print("=" * 76)
print("BACKUP COMPARADO")
print("=" * 76)
print("  arquivo:", bk.name)
print()

antes = {}
con = sqlite3.connect(str(bk))
con.row_factory = sqlite3.Row
for r in con.execute("SELECT * FROM reembolsos"):
    antes[r["numero_remessa"]] = dict(r)
con.close()

depois = {r.get("numero_remessa"): r for r in db.listar()}

print("  linhas no backup :", len(antes))
print("  linhas hoje      :", len(depois))

so_no_backup = sorted(set(antes) - set(depois))
so_hoje = sorted(set(depois) - set(antes))
if so_no_backup:
    print("  sumiram:", so_no_backup[:10])
if so_hoje:
    print("  apareceram:", so_hoje[:10])
if not so_no_backup and not so_hoje:
    print("  nenhuma linha criada ou removida")

print()
print("=" * 76)
print("STATUS")
print("=" * 76)
c_antes = Counter(r.get("status") for r in antes.values())
c_depois = Counter(r.get("status") for r in depois.values())
for st in sorted(set(c_antes) | set(c_depois)):
    a, d = c_antes.get(st, 0), c_depois.get(st, 0)
    marca = "" if a == d else "   <-- %+d" % (d - a)
    print("  %-24s %4d -> %4d%s" % (st, a, d, marca))

print()
print("=" * 76)
print("VALORES QUE MUDARAM")
print("=" * 76)
mudancas = []
for remessa, hoje in depois.items():
    ontem = antes.get(remessa) or {}
    v_ontem = num(ontem.get("valor_reembolso_cliente"))
    v_hoje = num(hoje.get("valor_reembolso_cliente"))
    if abs(v_hoje - v_ontem) > 0.001:
        mudancas.append((
            remessa,
            v_ontem,
            v_hoje,
            num(hoje.get("valor_guia")),
            ontem.get("status"),
            hoje.get("status"),
        ))

delta = sum(m[2] - m[1] for m in mudancas)
print("  linhas alteradas:", len(mudancas))
print("  soma das diferencas: %.2f" % delta)
print()
for remessa, vo, vh, guia, so, sh in sorted(mudancas):
    bate = "bate" if abs(vh - guia) <= 0.02 else "DIFERE"
    print("  %-18s %9.2f -> %9.2f  (guia %8.2f %s)"
          % (remessa, vo, vh, guia, bate))
    print("  %-18s %s -> %s" % ("", so, sh))

print()
print("=" * 76)
print("REVISAO_MANUAL NA FILA?")
print("=" * 76)
em_revisao = list(getattr(config, "STATUS_EM_REVISAO", ()))
print("  STATUS_EM_REVISAO:", em_revisao)

no_relatorio = [r for r in depois.values() if r.get("status") == "REVISAO_MANUAL"]
print("  remessas em REVISAO_MANUAL:", len(no_relatorio))

if "REVISAO_MANUAL" in em_revisao:
    print("  OK: entram na fila de revisao")
else:
    print("  ALERTA: nao estao em STATUS_EM_REVISAO - nao aparecem na tela")
    for r in no_relatorio:
        print("    %-18s %s" % (
            r.get("numero_remessa"),
            str(r.get("motivo_incompleta") or "")[:44],
        ))
