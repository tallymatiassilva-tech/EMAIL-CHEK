"""Retira as faturas da Jadlog de caminho_comp_cliente.

DRY-RUN POR PADRAO. Nao altera nada sem --aplicar.

O PROBLEMA
    Fatura nao e comprovante de pagamento. Enquanto estiver em
    caminho_comp_cliente, a conciliacao tenta casar a fatura com
    reembolso e a estatistica de instituicao conta os registros
    FATURA DA JADLOG como se fossem banco pagador.

O QUE FAZ COM --aplicar
    1. backup do .db em _backups/<timestamp>/
    2. por fatura CONFIRMADA:
         caminho_comp_cliente     = NULL
         valor_reembolso_cliente  = NULL
         data_reembolso_cliente   = NULL
         cnpj_comprovante         = NULL
         cnpj_divergente          = NULL
         layout_comprovante       = NULL
         instituicao_comprovante  = NULL   (mantida com --manter-rotulo)
         motivo_incompleta        = NULL
         status                   = <valor de AGUARDANDO lido do banco>
         data_atualizacao         = agora
    3. grava _faturas_desvinculadas.csv com antes e depois
    4. confere o resultado no fim

O QUE NAO FAZ
    nao move arquivo, nao apaga PDF, nao reprocessa remessa.

TRAVAS
    - so desvincula o que tiver o padrao de invoice no TEXTO do PDF
    - arquivo ausente ou sem texto entra como CONFERIR e nao e tocado
    - mais de 3 confirmadas sem --forcar: para
    - sem backup efetivado: nao escreve

ATENCAO
    Sem regra no document_classifier, um reprocessamento completo
    vincula as faturas de novo. Isto limpa o banco hoje, nao amanha.

USO
    python desvincular_faturas.py                     # dry-run
    python desvincular_faturas.py --aplicar
    python desvincular_faturas.py --aplicar --forcar
    python desvincular_faturas.py --aplicar --manter-rotulo
"""
import csv
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

try:
    import pymupdf
except Exception:
    try:
        import fitz as pymupdf
    except Exception:
        pymupdf = None

APLICAR = "--aplicar" in sys.argv
FORCAR = "--forcar" in sys.argv
MANTER_ROTULO = "--manter-rotulo" in sys.argv
ESPERADAS = 3

PADRAO_FATURA = re.compile(
    r"invoice\s+jadlog|n[ºo°]\s*da\s*fatura"
    r"|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp",
    re.I,
)
NOME_FATURA = re.compile(r"invoice|fatura", re.I)


def texto_pdf(p):
    if pymupdf is None:
        return ""
    try:
        with pymupdf.open(p) as d:
            return re.sub(r"\s+", " ",
                          "\n".join(pg.get_text() for pg in d)).strip()
    except Exception:
        return ""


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

# ---------------------------------------------------------------- status
# Lido do banco, nunca montado a partir do Enum. str(Status.X) pode
# devolver "Status.X" em vez do valor gravado, e o UPDATE falharia.
with db.cursor() as c:
    c.execute("SELECT DISTINCT status FROM reembolsos WHERE status IS NOT NULL")
    valores = [dict(r)["status"] for r in c.fetchall()]

STATUS_NOVO = next((v for v in valores if "AGUARDANDO" in str(v).upper()), None)
if not STATUS_NOVO:
    raise SystemExit(
        "nao encontrei status AGUARDANDO no banco. Valores presentes: %s"
        % sorted(str(v) for v in valores)
    )

# ---------------------------------------------------------------- coleta
campos = ["numero_remessa", "cliente", "status",
          "caminho_comp_cliente"]
for op in ("instituicao_comprovante", "layout_comprovante", "valor_guia"):
    if op in existentes:
        campos.append(op)

with db.cursor() as c:
    c.execute(
        "SELECT %s FROM reembolsos WHERE caminho_comp_cliente IS NOT NULL "
        "AND caminho_comp_cliente <> '' ORDER BY numero_remessa"
        % ", ".join(campos)
    )
    regs = [dict(r) for r in c.fetchall()]

candidatas = []
for r in regs:
    nome = Path(r["caminho_comp_cliente"]).name
    sinais = []
    if r.get("instituicao_comprovante") == "FATURA DA JADLOG":
        sinais.append("instituicao")
    if (r.get("layout_comprovante") or "").lower() == "fatura":
        sinais.append("layout")
    if NOME_FATURA.search(nome):
        sinais.append("nome")
    if not sinais:
        continue

    p = Path(r["caminho_comp_cliente"])
    if not p.is_file():
        candidatas.append((r, "ARQUIVO AUSENTE", "conferir", sinais))
        continue
    t = texto_pdf(p)
    if len(t) < 40:
        candidatas.append((r, "SEM TEXTO LEGIVEL", "conferir", sinais))
        continue
    if PADRAO_FATURA.search(t):
        candidatas.append((r, "FATURA CONFIRMADA", "fatura", sinais))
    else:
        candidatas.append((r, "NAO PARECE FATURA", "conferir", sinais))

confirmadas = [c for c in candidatas if c[2] == "fatura"]
conferir = [c for c in candidatas if c[2] == "conferir"]

# ---------------------------------------------------------------- relatorio
print("=" * 78)
print("FATURAS EM caminho_comp_cliente")
print("=" * 78)
print("  com comprovante gravado : %d" % len(regs))
print("  candidatos por rotulo   : %d" % len(candidatas))
print()

for r, veredito, tipo, sinais in candidatas:
    print("-" * 78)
    print("  REMESSA  : %s" % r["numero_remessa"])
    print("  CLIENTE  : %s" % (r.get("cliente") or "-")[:54])
    print("  STATUS   : %s" % (r.get("status") or "-"))
    print("  VALOR    : %s" % (r.get("valor_guia") or "-"))
    print("  ARQUIVO  : %s" % Path(r["caminho_comp_cliente"]).name[:56])
    print("  ROTULO   : inst=%s  layout=%s"
          % (r.get("instituicao_comprovante") or "-",
             r.get("layout_comprovante") or "-"))
    print("  SINAL    : %s" % ", ".join(sinais))
    print("  VEREDITO : %s" % veredito)

print()
print("=" * 78)
print("PLANO")
print("=" * 78)
print("  confirmadas como fatura : %d" % len(confirmadas))
print("  para conferir           : %d  (intocadas)" % len(conferir))
print("  status novo             : %s" % STATUS_NOVO)
print("  rotulo instituicao      : %s"
      % ("MANTIDO" if MANTER_ROTULO else "limpo"))

relatorio = Path("_faturas_desvinculadas.csv")
with relatorio.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["remessa", "cliente", "status_anterior", "status_novo",
                "valor_guia", "arquivo", "instituicao_anterior",
                "layout_anterior", "veredito"])
    for r, veredito, tipo, _ in candidatas:
        w.writerow([r["numero_remessa"], r.get("cliente"),
                    r.get("status"),
                    STATUS_NOVO if tipo == "fatura" else r.get("status"),
                    r.get("valor_guia"),
                    Path(r["caminho_comp_cliente"]).name,
                    r.get("instituicao_comprovante"),
                    r.get("layout_comprovante"), veredito])
print()
print("  relatorio: %s" % relatorio.resolve())

if not confirmadas:
    print()
    print("  Nada a alterar. fim.")
    raise SystemExit(0)

if len(confirmadas) > ESPERADAS and not FORCAR:
    print()
    print("  PARADO: %d confirmadas, esperado no maximo %d."
          % (len(confirmadas), ESPERADAS))
    print("  Confira o relatorio. Use --forcar se estiver correto.")
    raise SystemExit(1)

if not APLICAR:
    print()
    print("=" * 78)
    print("DRY-RUN. Nada foi gravado.")
    print("=" * 78)
    print("  aplicar: python desvincular_faturas.py --aplicar")
    print("fim.")
    raise SystemExit(0)

# ---------------------------------------------------------------- backup
banco = arquivo_banco()
if banco is None or not banco.is_file():
    raise SystemExit("banco nao localizado para backup. nada foi alterado.")

pasta = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
pasta.mkdir(parents=True, exist_ok=True)
destino = pasta / banco.name
shutil.copy2(banco, destino)
if not destino.is_file() or destino.stat().st_size != banco.stat().st_size:
    raise SystemExit("backup nao conferiu. nada foi alterado.")
print()
print("  backup : %s" % destino.resolve())

# ---------------------------------------------------------------- update
novos = {
    "caminho_comp_cliente": None,
    "status": STATUS_NOVO,
    "motivo_incompleta": None,
    "data_atualizacao": datetime.now().isoformat(timespec="seconds"),
}
for col in ("valor_reembolso_cliente", "data_reembolso_cliente",
            "cnpj_comprovante", "cnpj_divergente", "layout_comprovante"):
    if col in existentes:
        novos[col] = None
if not MANTER_ROTULO and "instituicao_comprovante" in existentes:
    novos["instituicao_comprovante"] = None

aplicadas, falhas = 0, []
for r, _, _, _ in confirmadas:
    try:
        with db.cursor() as cur:
            sets = ", ".join("%s=?" % k for k in novos)
            cur.execute(
                "UPDATE reembolsos SET %s WHERE numero_remessa=?" % sets,
                list(novos.values()) + [r["numero_remessa"]],
            )
        aplicadas += 1
    except Exception as e:
        falhas.append((r["numero_remessa"], str(e)))

print("  aplicadas: %d" % aplicadas)
for rem, erro in falhas:
    print("    FALHA %s -> %s" % (rem, erro))

# ---------------------------------------------------------------- conferencia
print()
print("=" * 78)
print("CONFERENCIA")
print("=" * 78)
with db.cursor() as c:
    c.execute("SELECT COUNT(*) AS n FROM reembolsos "
              "WHERE caminho_comp_cliente IS NOT NULL "
              "AND caminho_comp_cliente <> ''")
    com_comp = dict(c.fetchone())["n"]

with db.cursor() as c:
    c.execute("SELECT COUNT(*) AS n FROM reembolsos WHERE status = ?",
              (STATUS_NOVO,))
    em_espera = dict(c.fetchone())["n"]

resta = 0
if "instituicao_comprovante" in existentes:
    with db.cursor() as c:
        c.execute("SELECT COUNT(*) AS n FROM reembolsos "
                  "WHERE instituicao_comprovante = 'FATURA DA JADLOG'")
        resta = dict(c.fetchone())["n"]

print("  com comprovante do cliente   : %d" % com_comp)
print("  em %-25s : %d" % (STATUS_NOVO, em_espera))
print("  ainda rotulados FATURA       : %d" % resta)
print()
if resta == 0 and aplicadas:
    print("  OK. As faturas sairam e as remessas voltaram para a espera.")
else:
    print("  Confira: se resta > 0, sobrou rotulo de fatura no banco.")
print()
print("  rollback, se precisar:")
print("    copy %s data\\reembolsos_v5.db" % destino.resolve())
print()
print("fim.")
