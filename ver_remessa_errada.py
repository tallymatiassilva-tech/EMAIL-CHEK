"""Remessa 18249200615464 fora do lote: impacto na soma e no banco.

POR QUE
    O cliente informou que essa remessa nao pertence a ele. Ela chegou
    errada, por isso o valor nunca fechou com o comprovante.

    Mas a planilha soma R$ 760,02 em 30 remessas e o comprovante e de
    R$ 760,02. Se ela sair, a soma das 29 precisa ser checada: ou continua
    fechando (e o valor dela na planilha e zero/duplicado), ou sobra
    diferenca (e o comprovante inclui valor que nao e dele).

    Este script responde isso antes de qualquer alteracao.

Somente leitura.
"""
import openpyxl
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO, Status

ALVO = "18249200615464"


def planilha_do_lote():
    for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
        if not pasta.is_dir():
            continue
        for f in pasta.iterdir():
            if f.is_file() and f.name.lower().startswith("junto"):
                return f
    return None


arq = planilha_do_lote()
wb = openpyxl.load_workbook(arq, read_only=True, data_only=True)
ws = wb[wb.sheetnames[0]]
dados = list(ws.iter_rows(values_only=True))
wb.close()

cab = [str(c or "").strip().upper() for c in dados[0]]
i_r, i_v, i_e = cab.index("REMESSA"), cab.index("VALOR"), cab.index("EMAIL")
i_nf = cab.index("NF") if "NF" in cab else None

linhas = []
for r in dados[1:]:
    if len(r) <= i_r:
        continue
    rem = str(r[i_r] or "").strip()
    if not rem.isdigit() or len(rem) != 14:
        continue
    linhas.append({
        "remessa": rem,
        "valor": float(r[i_v]) if isinstance(r[i_v], (int, float)) else 0.0,
        "grupo": str(r[i_e]) if len(r) > i_e and r[i_e] is not None else "",
        "nf": r[i_nf] if i_nf is not None and len(r) > i_nf else None,
    })

print("=" * 70)
print("1. A REMESSA NA PLANILHA")
print("=" * 70)
achada = [l for l in linhas if l["remessa"] == ALVO]
if not achada:
    print("  nao esta na planilha")
else:
    for l in achada:
        print("  remessa: %s" % l["remessa"])
        print("  NF     : %s" % l["nf"])
        print("  valor  : R$ %.2f" % l["valor"])
        print("  grupo  : %s" % (l["grupo"] or "(sem grupo)"))

print()
print("=" * 70)
print("2. A SOMA SEM ELA")
print("=" * 70)
total_30 = round(sum(l["valor"] for l in linhas), 2)
restantes = [l for l in linhas if l["remessa"] != ALVO]
total_29 = round(sum(l["valor"] for l in restantes), 2)
valor_dela = round(total_30 - total_29, 2)

print("  30 remessas      : R$ %8.2f" % total_30)
print("  valor dela       : R$ %8.2f" % valor_dela)
print("  29 remessas      : R$ %8.2f" % total_29)
print("  comprovante      : R$ %8.2f" % 760.02)
print()
print("  29 fecham com o comprovante? ",
      abs(total_29 - 760.02) < 0.01)
if abs(total_29 - 760.02) >= 0.01:
    print("  diferenca que sobra       : R$ %8.2f"
          % round(total_29 - 760.02, 2))

print()
print("  por grupo, sem ela:")
for g in sorted({l["grupo"] for l in restantes}):
    grupo = [l for l in restantes if l["grupo"] == g]
    print("    grupo %-10s %2d  R$ %8.2f"
          % (g or "(vazio)", len(grupo), sum(l["valor"] for l in grupo)))

print()
print("=" * 70)
print("3. O QUE O BANCO TEM DELA")
print("=" * 70)
reg = db.buscar_por_remessa(ALVO)
if not reg:
    print("  nao existe no banco")
else:
    for k in ("numero_remessa", "status", "cliente", "cnpj_cliente",
              "cnpj_guia", "valor_guia", "valor_pago_jadlog",
              "valor_reembolso_cliente", "data_vencimento",
              "data_pagamento_jadlog", "data_reembolso_cliente",
              "motivo_incompleta", "caminho_guia", "caminho_comp_jadlog",
              "caminho_comp_cliente"):
        v = reg.get(k)
        if isinstance(v, str) and len(v) > 46:
            v = "..." + v[-44:]
        print("  %-26s %r" % (k, v))

print()
print("=" * 70)
print("4. OUTRAS REMESSAS DO MESMO CNPJ / NF")
print("=" * 70)
if reg:
    cnpj = reg.get("cnpj_guia") or reg.get("cnpj_cliente")
    if cnpj:
        with db.cursor() as cur:
            cur.execute(
                "SELECT numero_remessa, status, valor_guia FROM reembolsos "
                "WHERE (cnpj_guia = ? OR cnpj_cliente = ?) AND numero_remessa != ? "
                "LIMIT 8", (cnpj, cnpj, ALVO))
            outras = cur.fetchall()
        print("  cnpj %s -> %d outra(s) remessa(s)" % (cnpj, len(outras)))
        for o in outras:
            print("    %-16s %-22s guia R$ %.2f"
                  % (o["numero_remessa"], o["status"], o["valor_guia"] or 0))
    else:
        print("  sem CNPJ no banco")

print()
print("=" * 70)
print("5. STATUS DISPONIVEIS NO CONFIG")
print("=" * 70)
for nome in dir(Status):
    if nome.startswith("_"):
        continue
    v = getattr(Status, nome)
    if isinstance(v, str):
        print("  %-26s %r" % (nome, v))

print()
print("=" * 70)
print("6. TABELAS DE LOTE AGORA")
print("=" * 70)
with db.cursor() as cur:
    cur.execute("SELECT * FROM lotes")
    for lote in cur.fetchall():
        print("  lote %s | %s | R$ %.2f | %d remessas"
              % (lote["id"], lote["arquivo"], lote["valor_declarado"],
                 lote["qtd_remessas"]))
    cur.execute(
        "SELECT lote_id, numero_remessa, valor_declarado, grupo "
        "FROM lote_remessas WHERE numero_remessa = ?", (ALVO,))
    vinc = cur.fetchall()
    print("  vinculo da %s: %s" % (ALVO, [dict(v) for v in vinc] or "nenhum"))
