"""Quem deve preencher valor_reembolso_esperado, e o que a conciliacao faz sem ele.

1. Quem escreve na coluna (codigo).
2. O que a task pendente tem hoje: status AGUARDANDO com valor esperado nulo.
3. Simulacao: um comprovante real contra os pendentes reais do mesmo CNPJ.
4. Como o junta/tabela EMAIL se relaciona com o envio.

Somente leitura. Nao grava nada.
"""
import re
from pathlib import Path

import database as db
from config import Status

print("=" * 72)
print("1. QUEM ESCREVE valor_reembolso_esperado")
print("=" * 72)
achou = False
for arq in sorted(Path(".").glob("*.py")):
    if arq.name.startswith(("patch_", "ver_", "raiox", "auditar", "ler_",
                            "classificar_", "diagnos", "preencher_", "carga_")):
        continue
    try:
        linhas = arq.read_text(encoding="utf-8-sig",
                               errors="ignore").splitlines()
    except OSError:
        continue
    for i, l in enumerate(linhas, 1):
        b = l.strip()
        if not b or b.startswith("#"):
            continue
        if "valor_reembolso_esperado" in b:
            achou = True
            print("  %-22s L%-5d %s" % (arq.name, i, b[:68]))
if not achou:
    print("  nenhuma escrita encontrada fora de carga_v5")

print()
print("=" * 72)
print("2. PENDENTES REAIS E O QUE ELAS TÊM")
print("=" * 72)
with db.cursor() as cur:
    cur.execute("PRAGMA table_info(reembolsos)")
    cols = {r["name"] for r in cur.fetchall()}
tem_col = "valor_reembolso_esperado" in cols
print("  coluna existe:", tem_col)
with db.cursor() as cur:
    cur.execute(
        "SELECT COUNT(*) AS n FROM reembolsos WHERE status = ?",
        (Status.AGUARDANDO,))
    n_aguardando = cur.fetchone()["n"]
print("  remessas em AGUARDANDO:", n_aguardando)

if tem_col:
    with db.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS n FROM reembolsos "
            "WHERE status = ? AND cnpj_cliente IS NOT NULL "
            "AND TRIM(cnpj_cliente) <> ''", (Status.AGUARDANDO,))
        print("  com CNPJ preenchido   :", cur.fetchone()["n"])

print()
print("=" * 72)
print("3. SIMULACAO DA CONCILIACAO COM O DADO ATUAL")
print("=" * 72)
with db.cursor() as cur:
    cur.execute(
        """SELECT numero_remessa, cnpj_cliente, valor_guia,
                  valor_reembolso_cliente, valor_reembolso_esperado
           FROM reembolsos
           WHERE status = ? AND cnpj_cliente IS NOT NULL
           ORDER BY id LIMIT 6""", (Status.AGUARDANDO,))
    linhas = cur.fetchall()

try:
    from conciliation_engine import _combinacoes_validas, conciliar_reembolso_cliente
    for r in linhas:
        pendentes = [dict(r)]
        valor = r["valor_reembolso_cliente"] or r["valor_guia"] or 0
        combos = _combinacoes_validas(pendentes, float(valor or 0))
        res = conciliar_reembolso_cliente(pendentes, {"valor_reembolso": valor})
        print("  %s" % r["numero_remessa"])
        print("    valor_reembolso_esperado: %r" % r["valor_reembolso_esperado"])
        print("    combinacoes validas     : %d" % len(combos))
        print("    resultado do motor      : %s | %s"
              % (res.get("status"), (res.get("motivo") or "")[:52]))
except Exception as e:
    print("  simulacao indisponivel:", e)

print()
print("=" * 72)
print("4. COLUNA EMAIL DO junto.xlsx")
print("=" * 72)
arq = Path("junta_coluna.py")
print("  (o que a coluna EMAIL=1 controla precisa vir do codigo)")
for nome in ("coletar.py", "outlook_reader.py", "lote.py"):
    p = Path(nome)
    if not p.is_file():
        continue
    for i, l in enumerate(p.read_text(encoding="utf-8-sig",
                                      errors="ignore").splitlines(), 1):
        if re.search(r"\bemail\b.*=.*1|enviado|remessa_unica|primeira", l, re.I):
            print("  %-18s L%-5d %s" % (nome, i, l.strip()[:64]))
