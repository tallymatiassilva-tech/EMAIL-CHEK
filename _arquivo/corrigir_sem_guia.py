"""Devolve ao INCOMPLETA as remessas de fatura que ficaram sem guia.

DRY-RUN POR PADRAO. Nao altera nada sem --aplicar.

O PROBLEMA
    A limpeza das faturas rodou na v2, que manda as tres remessas para
    AGUARDANDO_REEMBOLSO. Duas delas nao tem guia legivel (só a fatura
    na pasta). Em AGUARDANDO e sem comprovante do cliente, o
    pipeline._pendencias_de_documento() isenta a remessa de revisao,
    entao elas saem da fila levando um problema nao registrado.

    A v3 corrigia isso decidindo o status pela existencia de guia. Este
    script aplica so essa parte, nas remessas que ficaram fora do lugar.

O QUE FAZ COM --aplicar
    1. backup do .db, conferido por tamanho
    2. para cada remessa de fatura SEM guia legivel:
         status            = INCOMPLETA
         motivo_incompleta = texto explicito
         data_atualizacao  = agora
    3. grava _faturas_corrigidas.csv
    4. confere o resultado

TRAVA
    - so toca em remessa cujo comprovante gravado NAO existe mais (a
      fatura foi desvinculada) E que nao tem guia legivel
    - remessa com guia legivel nao e tocada, ja esta no status certo
    - lista fixa de tres remessas conhecidas; se achar numero diferente
      de 2, para e pede --forcar

USO
    python corrigir_sem_guia.py
    python corrigir_sem_guia.py --aplicar
    python corrigir_sem_guia.py --aplicar --forcar
"""
import csv
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

APLICAR = "--aplicar" in sys.argv
FORCAR = "--forcar" in sys.argv
ESPERADAS = 2

MOTIVO = ("Fatura da Jadlog desvinculada do comprovante do cliente; "
          "remessa sem guia legivel")
ALVOS = ("18226901055723", "18226901141285", "18226901149915")


def arquivo_banco():
    with db.cursor() as c:
        c.execute("PRAGMA database_list")
        for row in c.fetchall():
            d = dict(row)
            if d.get("name") == "main" and d.get("file"):
                return Path(d["file"])
    return None


with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    existentes = {dict(r)["name"] for r in c.fetchall()}

with db.cursor() as c:
    c.execute("SELECT DISTINCT status FROM reembolsos WHERE status IS NOT NULL")
    valores = [str(dict(r)["status"]) for r in c.fetchall()]

STATUS_INCOMPLETA = next((v for v in valores if v == "INCOMPLETA"), None)
STATUS_ESPERA = next((v for v in valores if "AGUARDANDO" in v.upper()), None)
if not STATUS_INCOMPLETA:
    raise SystemExit("nao achei INCOMPLETA no banco. Valores: %s" % sorted(valores))


def guia_legivel(r):
    caminho = (r.get("caminho_guia") or "").strip()
    valor = r.get("valor_guia")
    if not caminho or valor in (None, ""):
        return False
    return Path(caminho).is_file()


campos = ["numero_remessa", "status", "valor_guia", "caminho_guia",
          "caminho_comp_cliente", "motivo_incompleta"]
campos = [c for c in campos if c in existentes]

with db.cursor() as c:
    marcas = ",".join("?" for _ in ALVOS)
    c.execute("SELECT %s FROM reembolsos WHERE numero_remessa IN (%s)"
              % (", ".join(campos), marcas), ALVOS)
    regs = [dict(r) for r in c.fetchall()]

print("=" * 78)
print("REMESSAS DE FATURA: status x guia")
print("=" * 78)
print("  encontradas : %d de %d esperadas" % (len(regs), len(ALVOS)))
print()

a_corrigir = []
for r in regs:
    tem = guia_legivel(r)
    sem_comp = not (r.get("caminho_comp_cliente") or "").strip()
    # so corrige se ainda esta em espera, sem guia e sem comprovante
    precisa = (sem_comp and not tem
               and str(r.get("status") or "") == str(STATUS_ESPERA))
    if precisa:
        a_corrigir.append(r)
    print("-" * 78)
    print("  %s" % r["numero_remessa"])
    print("    status atual  : %s" % r.get("status"))
    print("    guia legivel  : %s" % ("SIM" if tem else "NAO"))
    print("    comp_cliente  : %s" % (r.get("caminho_comp_cliente") or "(vazio)"))
    print("    motivo atual  : %s" % (r.get("motivo_incompleta") or "(sem motivo)"))
    print("    acao          : %s"
          % ("manter em INCOMPLETA com motivo" if precisa else "nao tocar"))

print()
print("=" * 78)
print("PLANO")
print("=" * 78)
print("  a corrigir : %d" % len(a_corrigir))
for r in a_corrigir:
    print("    %s -> %s" % (r["numero_remessa"], STATUS_INCOMPLETA))
print("  motivo     : %s" % MOTIVO)

if len(a_corrigir) != ESPERADAS and not FORCAR:
    print()
    print("  PARADO: esperava %d, encontrei %d." % (ESPERADAS, len(a_corrigir)))
    print("  Confira acima. Use --forcar se estiver correto.")
    raise SystemExit(1)

if not APLICAR:
    print()
    print("  DRY-RUN. Nada foi gravado.")
    print("  aplicar: python corrigir_sem_guia.py --aplicar")
    raise SystemExit(0)

# ---------------------------------------------------------------- backup
banco = arquivo_banco()
if banco is None or not banco.is_file():
    raise SystemExit("banco nao localizado para backup. nada foi alterado.")

pasta = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
pasta.mkdir(parents=True, exist_ok=True)
backup = pasta / banco.name
shutil.copy2(banco, backup)
if not backup.is_file() or backup.stat().st_size != banco.stat().st_size:
    raise SystemExit("backup nao conferiu. nada foi alterado.")
print()
print("  backup : %s" % backup.resolve())

# ---------------------------------------------------------------- update
agora = datetime.now().isoformat(timespec="seconds")
aplicadas, falhas = 0, []
for r in a_corrigir:
    try:
        with db.cursor() as cur:
            cur.execute(
                "UPDATE reembolsos SET status=?, motivo_incompleta=?, "
                "data_atualizacao=? WHERE numero_remessa=?",
                (STATUS_INCOMPLETA, MOTIVO, agora, r["numero_remessa"]),
            )
        aplicadas += 1
    except Exception as e:
        falhas.append((r["numero_remessa"], str(e)))

print("  corrigidas: %d" % aplicadas)
for rem, erro in falhas:
    print("    FALHA %s -> %s" % (rem, erro))

relatorio = Path("_faturas_corrigidas.csv")
with relatorio.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["remessa", "status_anterior", "status_novo", "motivo"])
    for r in a_corrigir:
        w.writerow([r["numero_remessa"], r.get("status"),
                    STATUS_INCOMPLETA, MOTIVO])
print("  relatorio : %s" % relatorio.resolve())

# ---------------------------------------------------------------- conferencia
print()
print("=" * 78)
print("CONFERENCIA")
print("=" * 78)
with db.cursor() as c:
    c.execute("SELECT status, COUNT(*) AS n FROM reembolsos "
              "GROUP BY status ORDER BY n DESC")
    for row in c.fetchall():
        d = dict(row)
        print("  %-26s %4d" % (d["status"], d["n"]))

print()
for r in a_corrigir:
    with db.cursor() as c:
        c.execute("SELECT status, motivo_incompleta FROM reembolsos "
                  "WHERE numero_remessa=?", (r["numero_remessa"],))
        d = dict(c.fetchone())
    print("  %s -> %s | %s"
          % (r["numero_remessa"], d["status"],
             (d["motivo_incompleta"] or "(sem motivo)")[:52]))

print()
print("  rollback:")
print('    copy "%s" "%s"' % (backup.resolve(), banco.resolve()))
print()
print("fim.")
