"""Verificacao do caso SICOOB - tolerante ao estado do schema.

LE SOMENTE. Nao grava no banco, nao altera nada.

CORRIGE A VERSAO ANTERIOR
    A v1 fazia SELECT de instituicao_comprovante sem checar se a coluna
    existia. Como a migracao rodou so em dry-run, o SELECT quebrou com
    "no such column". Agora as colunas sao detectadas por PRAGMA e a
    consulta se adapta: funciona antes e depois da migracao.

POR QUE ESTE CASO FICOU DE FORA
    O cruzamento entre nome do arquivo e instituicao no dry-run usava o
    filtro len(padrao) > 6. "sicoob" tem exatamente 6 caracteres e foi
    descartado. A deteccao fechou com SICOOB = 0, entao esse comprovante
    foi atribuido a outro banco - e ninguem conferiu.
"""
import json
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

CACHE = Path("cache_textos.json")
if not CACHE.is_file():
    raise SystemExit("cache_textos.json nao existe.")
cache = json.loads(CACHE.read_text(encoding="utf-8"))

MARCA_PAG = ("dados do pagador", "dados de quem esta pagando",
             "dados de quem está pagando", "quem pagou", "pagador pagador")
MARCA_REC = ("dados do recebedor", "dados de quem esta recebendo",
             "dados de quem está recebendo", "dados de quem recebe",
             "quem recebeu", "recebedor recebedor")
MARCA_ORG = ("origem e destino",)
TETO, JANELA, FOLGA = 520, 40, 20

ITAU_EMISSOR = (r"4090\s*1685", r"www\.itau\.com\.br", r"0800\s*570\s*0011")

BANCOS = {
    "ITAU": (r"4090\s*1685", r"www\.itau\.com\.br", r"ita[uú]\s*unibanco",
             r"\bbco\s+ita[uú]", r"banco\s+ita[uú]"),
    "BANCO_DO_BRASIL": (r"entre\s+contas\s+correntes\s+bb", r"bb\s*tecnologia",
                        r"banco\s+do\s+brasil", r"\bbco\s+do\s+brasil"),
    "CAIXA": (r"caixa\s+econ[oô]mica",),
    "BRADESCO": (r"bradesco",),
    "SANTANDER": (r"santander",),
    "NUBANK": (r"nubank", r"nu\s+pagamentos"),
    "INTER": (r"banco\s+inter", r"\bbco\s+inter",
              r"3003\s*4070", r"0800\s*940\s*7772"),
    "C6": (r"\bc6\s*bank\b",),
    "PICPAY": (r"picpay",),
    "MERCADO_PAGO": (r"mercado\s+pago",),
    "SICOOB": (r"sicoob", r"bancoob", r"cooperativa\s+de\s+cr[eé]dito"),
    "SICREDI": (r"sicredi",),
    "VIACREDI": (r"viacredi",),
    "CRESOL": (r"cresol",),
    "UNICRED": (r"unicred",),
    "BANRISUL": (r"banrisul",),
    "SAFRA": (r"\bsafra\b",),
}

PADRAO_FATURA = re.compile(
    r"invoice\s+jadlog|n[ºo°]\s*da\s*fatura"
    r"|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp"
)


def ancoras(t):
    raw = []
    for m, tipo in ([(x, "pag") for x in MARCA_PAG]
                    + [(x, "rec") for x in MARCA_REC]
                    + [(x, "org") for x in MARCA_ORG]):
        i = 0
        while True:
            p = t.find(m, i)
            if p < 0:
                break
            raw.append((p, tipo, len(m)))
            i = p + 1
    if not raw:
        return []
    raw.sort(key=lambda x: x[0])
    out, i = [], 0
    while i < len(raw):
        j = i
        while (j + 1 < len(raw) and raw[j + 1][1] == raw[j][1]
               and raw[j + 1][0] - raw[j][0] <= JANELA):
            j += 1
        out.append((raw[j][0] + raw[j][2], raw[j][1]))
        i = j + 1
    return sorted(out)


def bloco(t, tipo):
    anc = ancoras(t)
    alvo = [p for p, k in anc if k == tipo]
    if not alvo:
        return ""
    p = alvo[0]
    fim = next((q for q, _ in anc if q > p + FOLGA), len(t))
    return t[p:min(fim, p + TETO)]


def bancos_em(texto):
    out = []
    for nome, pats in BANCOS.items():
        for pat in pats:
            m = re.search(pat, texto)
            if m:
                out.append((nome, m.start(), m.group(0)))
                break
    return sorted(out, key=lambda x: x[1])


def por_rotulo(texto):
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
            return "ITAU", "emissor_itau"
    pag = bloco(t, "pag")
    if pag:
        n = por_rotulo(pag)
        if n:
            return n, "pagador_instituicao"
        b = bancos_em(pag)
        if b:
            return b[0][0], "pagador_inicio"
    org = bloco(t, "org")
    if org:
        n = por_rotulo(org)
        if n:
            return n, "origem_instituicao"
        b = bancos_em(org)
        if b:
            return b[0][0], "origem_inicio"
    if re.search(r"entre\s+contas\s+correntes\s+bb", t):
        return "BANCO_DO_BRASIL", "entre_contas"
    b = bancos_em(t[-420:])
    if len(b) == 1:
        return b[0][0], "rodape"
    rec = bloco(t, "rec")
    resto = t.replace(rec, " ") if rec else t
    if pag:
        resto = resto.replace(pag, " ")
    b = bancos_em(resto)
    if b:
        return b[0][0], "miolo"
    b = bancos_em(t[:220])
    if len(b) == 1:
        return b[0][0], "cabecalho"
    if re.search(r"via\s+sispag", t):
        return "BANCO_DO_BRASIL", "sispag"
    return None, "nenhuma"


with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    existentes = {r["name"] for r in c.fetchall()}

tem_inst = "instituicao_comprovante" in existentes
tem_lay = "layout_comprovante" in existentes

campos = ["numero_remessa", "cliente", "cnpj_cliente",
          "caminho_comp_cliente", "status"]
if tem_inst:
    campos.append("instituicao_comprovante")
if tem_lay:
    campos.append("layout_comprovante")

with db.cursor() as c:
    c.execute(
        "SELECT %s FROM reembolsos WHERE caminho_comp_cliente IS NOT NULL "
        "AND caminho_comp_cliente <> '' ORDER BY numero_remessa"
        % ", ".join(campos)
    )
    regs = [dict(r) for r in c.fetchall()]

print("=" * 78)
print("CASO SICOOB")
print("=" * 78)
print("  coluna instituicao_comprovante : %s"
      % ("EXISTE" if tem_inst else "NAO EXISTE (migracao nao aplicada)"))
print("  coluna layout_comprovante      : %s"
      % ("EXISTE" if tem_lay else "NAO EXISTE (migracao nao aplicada)"))
print()

no_nome, no_texto = [], []
for r in regs:
    nome = Path(r["caminho_comp_cliente"]).name
    if "sicoob" in nome.lower() or "bancoob" in nome.lower():
        no_nome.append(r)
    t = cache.get(str(Path(r["caminho_comp_cliente"])), "")
    if re.search(r"sicoob|bancoob", t):
        no_texto.append(r)

print("  com SICOOB no NOME do arquivo : %d" % len(no_nome))
print("  com SICOOB no TEXTO           : %d" % len(no_texto))
print()

vistos = set()
revisar = 0

for r in no_nome + no_texto:
    if r["numero_remessa"] in vistos:
        continue
    vistos.add(r["numero_remessa"])

    nome = Path(r["caminho_comp_cliente"]).name
    t = cache.get(str(Path(r["caminho_comp_cliente"])), "")

    print("-" * 78)
    print("  REMESSA : %s" % r["numero_remessa"])
    print("  CLIENTE : %s" % (r["cliente"] or "-"))
    print("  CNPJ    : %s" % (r["cnpj_cliente"] or "-"))
    print("  ARQUIVO : %s" % nome)
    print("  STATUS  : %s" % r.get("status"))
    if tem_inst:
        print("  NO BANCO: %s / %s"
              % (r.get("instituicao_comprovante") or "(vazio)",
                 r.get("layout_comprovante") or "(vazio)"))

    if len(t.strip()) < 40:
        print("  TEXTO   : sem texto (escaneado) - so OCR resolve")
        continue

    inst, regra = detectar(t)
    print("  DETECCAO: %s  (regra: %s)" % (inst, regra))

    achados = bancos_em(t)
    print("  BANCOS NO TEXTO: %s"
          % (", ".join("%s@%d" % (n, p) for n, p, _ in achados) or "(nenhum)"))

    m = re.search(r"sicoob|bancoob", t)
    if m:
        ini = max(0, m.start() - 180)
        fim = min(len(t), m.end() + 180)
        print("  TRECHO COM SICOOB:")
        print("    ...%s..." % t[ini:fim].replace("\n", " "))

    pag = bloco(t, "pag")
    if pag:
        print("  BLOCO DO PAGADOR: %s" % pag.replace("\n", " ")[:200])
    rec = bloco(t, "rec")
    if rec:
        print("  BLOCO DO RECEBEDOR: %s" % rec.replace("\n", " ")[:140])

    if tem_inst and r.get("instituicao_comprovante") != "SICOOB":
        revisar += 1

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)

if not vistos:
    print("  nenhum comprovante menciona SICOOB, no nome ou no texto.")
    print("  O caso do arquivo comprovante_cliente_SICOOB_... nao aparece")
    print("  entre os com comprovante do cliente. Pode ter sido resolvido,")
    print("  renomeado ou estar na fila sem comprovante.")
elif not tem_inst:
    print("  %d comprovante(s) citam SICOOB. A coluna ainda nao existe,"
          % len(vistos))
    print("  entao nao ha valor gravado para comparar. Rode a migracao com")
    print("  --aplicar e depois repita esta verificacao.")
else:
    if revisar:
        print("  %d comprovante(s) citam SICOOB mas estao gravados com outro"
              % revisar)
        print("  valor. Veja os trechos acima: se o SICOOB aparece no bloco")
        print("  do pagador, a assinatura precisa de ajuste.")
    else:
        print("  todos os que citam SICOOB ja estao gravados como SICOOB.")

print()
print("fim. nada foi alterado.")
