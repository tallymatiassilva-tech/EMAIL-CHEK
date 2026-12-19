"""Migracao: adiciona instituicao_comprovante e layout_comprovante.

DRY-RUN por padrao. Rode com --aplicar para gravar.

ORDEM OBRIGATORIA
    upsert_reembolso() filtra as chaves pelas colunas REAIS da tabela
    (PRAGMA table_info). Se o pipeline mandar instituicao_comprovante
    antes da coluna existir, o campo e descartado com aviso no log e a
    planilha sai vazia, sem erro. Por isso: coluna primeiro, patch
    depois.

O QUE FAZ
    1. copia o .db para _backups/<timestamp> antes de qualquer ALTER
    2. cria as duas colunas, se faltarem
    3. preenche os 234 registros a partir de cache_textos.json
    4. confere o resultado e mostra a distribuicao
    5. cruza nome do arquivo com instituicao detectada

NAO FAZ
    nao altera data_atualizacao (senao a lista de movimentacoes do
    dashboard se bagunca), nao move arquivo, nao reprocessa remessa.
"""
import json
import re
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

APLICAR = "--aplicar" in sys.argv
CACHE = Path("cache_textos.json")

COLUNAS_NOVAS = (
    ("instituicao_comprovante", "TEXT"),
    ("layout_comprovante", "TEXT"),
)

# ---------------------------------------------------------------- v7 validada
MARCA_PAG = ["dados do pagador", "dados de quem esta pagando",
             "dados de quem está pagando", "quem pagou", "pagador pagador"]
MARCA_REC = ["dados do recebedor", "dados de quem esta recebendo",
             "dados de quem está recebendo", "dados de quem recebe",
             "quem recebeu", "recebedor recebedor"]
MARCA_ORG = ["origem e destino"]
TETO, JANELA_GRUPO, FOLGA_FIM = 520, 40, 20

ITAU_EMISSOR = [r"4090\s*1685", r"www\.itau\.com\.br", r"0800\s*570\s*0011"]

BANCOS = {
    "ITAU": [r"4090\s*1685", r"www\.itau\.com\.br", r"ita[uú]\s*unibanco",
             r"\bbco\s+ita[uú]", r"banco\s+ita[uú]"],
    "BANCO_DO_BRASIL": [r"entre\s+contas\s+correntes\s+bb", r"bb\s*tecnologia",
                        r"banco\s+do\s+brasil", r"\bbco\s+do\s+brasil"],
    "CAIXA": [r"caixa\s+econ[oô]mica"],
    "BRADESCO": [r"bradesco"],
    "SANTANDER": [r"santander"],
    "NUBANK": [r"nubank", r"nu\s+pagamentos"],
    "INTER": [r"banco\s+inter", r"\bbco\s+inter",
              r"3003\s*4070", r"0800\s*940\s*7772"],
    "C6": [r"\bc6\s*bank\b"],
    "PICPAY": [r"picpay"],
    "MERCADO_PAGO": [r"mercado\s+pago"],
    "SICOOB": [r"sicoob"],
    "SICREDI": [r"sicredi"],
    "VIACREDI": [r"viacredi"],
    "CRESOL": [r"cresol"],
    "UNICRED": [r"unicred"],
    "BANRISUL": [r"banrisul"],
    "SAFRA": [r"\bsafra\b"],
}

PADRAO_FATURA = re.compile(
    r"invoice\s+jadlog|n[ºo°]\s*da\s*fatura"
    r"|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp"
)
LAYOUT_PRIORIDADE = [
    ("pix", r"\bpix\b"),
    ("entre_contas", r"entre\s+contas"),
    ("ted", r"\bted\b"),
    ("doc", r"\bdoc\b"),
    ("transferencia", r"transfer[eê]ncia"),
]


def ancoras(t):
    raw = []
    for marca, tipo in ([(m, "pag") for m in MARCA_PAG]
                        + [(m, "rec") for m in MARCA_REC]
                        + [(m, "org") for m in MARCA_ORG]):
        i = 0
        while True:
            p = t.find(marca, i)
            if p < 0:
                break
            raw.append((p, tipo, len(marca)))
            i = p + 1
    if not raw:
        return []
    raw.sort(key=lambda x: x[0])
    out, i = [], 0
    while i < len(raw):
        j = i
        while (j + 1 < len(raw) and raw[j + 1][1] == raw[j][1]
               and raw[j + 1][0] - raw[j][0] <= JANELA_GRUPO):
            j += 1
        out.append((raw[j][0] + raw[j][2], raw[j][1]))
        i = j + 1
    return sorted(out)


def bloco(t, tipo, teto=TETO):
    anc = ancoras(t)
    alvo = [p for p, k in anc if k == tipo]
    if not alvo:
        return ""
    p = alvo[0]
    fim = next((q for q, _ in anc if q > p + FOLGA_FIM), len(t))
    return t[p:min(fim, p + teto)]


def bancos_em(texto):
    out = []
    for nome, pats in BANCOS.items():
        for pat in pats:
            m = re.search(pat, texto)
            if m:
                out.append((nome, m.start(), m.group(0)))
                break
    return sorted(out, key=lambda x: x[1])


def por_instituicao(texto):
    m = re.search(r"institui[cç][aã]o", texto)
    if not m:
        return None
    b = bancos_em(texto[m.end():])
    if not b or b[0][1] > 80:
        return None
    return b[0][0]


def detectar(t):
    for pat in ITAU_EMISSOR:
        if re.search(pat, t):
            return "ITAU"
    pag = bloco(t, "pag")
    if pag:
        n = por_instituicao(pag)
        if n:
            return n
        b = bancos_em(pag)
        if b:
            return b[0][0]
    org = bloco(t, "org")
    if org:
        n = por_instituicao(org)
        if n:
            return n
        b = bancos_em(org)
        if b:
            return b[0][0]
    if re.search(r"entre\s+contas\s+correntes\s+bb", t):
        return "BANCO_DO_BRASIL"
    b_rod = bancos_em(t[-420:])
    if len(b_rod) == 1:
        return b_rod[0][0]
    rec = bloco(t, "rec")
    resto = t.replace(rec, " ") if rec else t
    if pag:
        resto = resto.replace(pag, " ")
    b = bancos_em(resto)
    if b:
        return b[0][0]
    b_cab = bancos_em(t[:220])
    if len(b_cab) == 1:
        return b_cab[0][0]
    if re.search(r"via\s+sispag", t):
        return "BANCO_DO_BRASIL"
    return None


def layout_de(t):
    if PADRAO_FATURA.search(t):
        return "fatura"
    for nome, pat in LAYOUT_PRIORIDADE:
        if re.search(pat, t):
            return nome
    return "indefinido"


# ---------------------------------------------------------------- leitura
if not CACHE.is_file():
    raise SystemExit("cache_textos.json nao existe.")
cache = json.loads(CACHE.read_text(encoding="utf-8"))

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, caminho_comp_cliente FROM reembolsos "
        "ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]

    c.execute("PRAGMA database_list")
    dbinfo = c.fetchall()
caminho_db = dbinfo[0]["file"] if dbinfo else ""

print("=" * 78)
print("MIGRACAO - %s" % ("APLICAR" if APLICAR else "DRY-RUN"))
print("=" * 78)
print("  registros         : %d" % len(regs))
print("  banco de dados    : %s" % caminho_db)

# ---------------------------------------------------------------- planejamento
plano = []
dist_inst = Counter()
dist_lay = Counter()
divergentes = []

BANCO_NO_NOME = [(n, re.compile(p, re.I)) for n, pats in BANCOS.items()
                 for p in pats if len(p) > 6]

for r in regs:
    caminho = r.get("caminho_comp_cliente") or ""
    nome = Path(caminho).name if caminho else ""
    t = cache.get(str(Path(caminho)), "") if caminho else ""

    if not caminho:
        plano.append((r["numero_remessa"], None, None))
        dist_inst["(sem comprovante)"] += 1
        dist_lay["(sem comprovante)"] += 1
        continue
    if len(t.strip()) < 40:
        plano.append((r["numero_remessa"], "NAO INFORMADO - ESCANEADO", "indefinido"))
        dist_inst["NAO INFORMADO - ESCANEADO"] += 1
        dist_lay["indefinido"] += 1
        continue

    lay = layout_de(t)
    if lay == "fatura":
        plano.append((r["numero_remessa"], "FATURA DA JADLOG", "fatura"))
        dist_inst["FATURA DA JADLOG"] += 1
        dist_lay["fatura"] += 1
        continue

    inst = detectar(t) or "NAO INFORMADO"
    plano.append((r["numero_remessa"], inst, lay))
    dist_inst[inst] += 1
    dist_lay[lay] += 1

    # cruza nome do arquivo com a deteccao
    for banco, pat in BANCO_NO_NOME:
        if pat.search(nome) and banco != inst:
            divergentes.append((r["numero_remessa"], nome, banco, inst))
            break

print()
print("  INSTITUICAO QUE SERA GRAVADA")
for k, v in dist_inst.most_common():
    print("    %-30s %4d" % (k, v))
print()
print("  LAYOUT QUE SERA GRAVADO")
for k, v in dist_lay.most_common():
    print("    %-30s %4d" % (k, v))

if divergentes:
    print()
    print("  ATENCAO: NOME DO ARQUIVO CITA BANCO DIFERENTE DA DETECCAO (%d)"
          % len(divergentes))
    for rem, nome, banco, inst in divergentes[:12]:
        print("    %-18s %-46s nome diz %-16s deteccao diz %s"
              % (rem, nome[:46], banco, inst))

# ---------------------------------------------------------------- execucao
if not APLICAR:
    print()
    print("=" * 78)
    print("  DRY-RUN: nada foi gravado. Use --aplicar")
    print("=" * 78)
    raise SystemExit(0)

if not caminho_db:
    raise SystemExit("nao consegui descobrir o arquivo do banco.")

destino = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
destino.mkdir(parents=True, exist_ok=True)
shutil.copy2(caminho_db, destino / Path(caminho_db).name)
print()
print("  backup: %s" % (destino / Path(caminho_db).name))

conn = db.get_conn()
existentes = {r["name"] for r in conn.execute("PRAGMA table_info(reembolsos)")}
for col, tipo in COLUNAS_NOVAS:
    if col in existentes:
        print("  %-26s ja existe" % col)
        continue
    conn.execute("ALTER TABLE reembolsos ADD COLUMN %s %s" % (col, tipo))
    print("  %-26s criada" % col)
conn.commit()

gravados = 0
for rem, inst, lay in plano:
    if inst is None and lay is None:
        continue
    conn.execute(
        "UPDATE reembolsos SET instituicao_comprovante=?, layout_comprovante=? "
        "WHERE numero_remessa=?",
        (inst, lay, rem),
    )
    gravados += 1
conn.commit()

print()
print("  registros atualizados: %d" % gravados)

with db.cursor() as c:
    c.execute(
        "SELECT COUNT(*) AS n FROM reembolsos "
        "WHERE instituicao_comprovante IS NOT NULL"
    )
    print("  com instituicao preenchida: %d" % c.fetchone()["n"])
    c.execute(
        "SELECT instituicao_comprovante AS i, COUNT(*) AS n FROM reembolsos "
        "GROUP BY i ORDER BY n DESC"
    )
    print()
    for r in c.fetchall():
        print("    %-30s %4d" % (r["i"], r["n"]))

print()
print("fim. patch no pipeline vem depois - a coluna precisa existir antes.")
