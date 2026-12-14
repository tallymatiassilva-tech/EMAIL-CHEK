"""Instituicao do comprovante do cliente - v7 FINAL.

O QUE A v6 ERROU
    O layout do Itau usa as marcações "dados de quem esta pagando" e
    "dados de quem esta recebendo". A v6 conhecia a primeira mas NAO a
    segunda: o bloco do pagador nao terminava, avancava 520 caracteres e
    engolia o "instituicao bco do brasil s.a." do RECEBEDOR (a Jadlog).
    O pagador do Itau traz so "agencia e conta", sem banco nomeado,
    entao o unico banco no bloco era o do recebedor e ele era aceito.

    5 comprovantes foram desviados por isso: Comprovante de pagamento,
    retenc_a~o.fiscal, comprovante jad biobene, comprovante jad Lamis,
    comprovante retencao parfum.

CORRECOES DA v7
    1. MARCA_REC ganha "dados de quem esta recebendo" e variantes. O
       bloco do pagador passa a parar antes do recebedor.
    2. ASSINATURA FORTE DE EMISSOR: 40901685 / itau.com.br / 0800 570
       0011 aparecem em 17 dos 187 comprovantes e em nenhum outro tipo.
       Como o emissor do comprovante e o banco do CLIENTE, essa
       assinatura e testada antes dos fallbacks de rodape, miolo e
       cabecalho.

REGRA FINAL
    1. assinatura forte de emissor Itau        -> ITAU
    2. bloco pagador, banco apos "instituicao"
    3. bloco pagador, banco mais a esquerda
    4. bloco origem (Mercado Pago)
    5. "entre contas correntes bb"
    6. rodape com um banco so
    7. miolo sem o recebedor
    8. cabecalho com um banco so
    9. "via sispag"

TESTES DE SANIDADE - todos tem que passar
    SANTANDER 77 | ITAU 17 | MERCADO_PAGO 4 | SICREDI 3 | VIACREDI 1
    CAIXA 3 | INTER 4 | cobertura 100%
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CACHE = Path("cache_textos.json")
if not CACHE.is_file():
    raise SystemExit("cache_textos.json nao existe.")

MARCA_PAG = ["dados do pagador", "dados de quem esta pagando",
             "dados de quem está pagando", "quem pagou", "pagador pagador"]
# v7: inclui as marcacoes do layout Itau no recebedor
MARCA_REC = ["dados do recebedor", "dados de quem esta recebendo",
             "dados de quem está recebendo", "dados de quem recebe",
             "quem recebeu", "recebedor recebedor"]
MARCA_ORG = ["origem e destino"]
TETO, JANELA_GRUPO, FOLGA_FIM = 520, 40, 20

# Assinatura do EMISSOR do comprovante = banco do cliente.
# 40901685 / itau.com.br / 0800 570 0011 aparecem em 17 dos 187.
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
        return "", -1
    p = alvo[0]
    fim = next((q for q, _ in anc if q > p + FOLGA_FIM), len(t))
    return t[p:min(fim, p + teto)], p


def bancos_em(texto):
    out = []
    for nome, pats in BANCOS.items():
        for pat in pats:
            m = re.search(pat, texto)
            if m:
                out.append((nome, m.start(), m.group(0)))
                break
    return sorted(out, key=lambda x: x[1])


def primeiro(texto):
    b = bancos_em(texto)
    return (b[0][0], b[0][2]) if b else (None, "")


def por_instituicao(texto):
    m = re.search(r"institui[cç][aã]o", texto)
    if not m:
        return None, ""
    b = bancos_em(texto[m.end():])
    if not b or b[0][1] > 80:
        return None, ""
    return b[0][0], b[0][2]


def detectar(t):
    # 1. emissor Itau: assinatura exclusiva, banco do cliente
    for pat in ITAU_EMISSOR:
        m = re.search(pat, t)
        if m:
            return "ITAU", "emissor_itau", m.group(0), "alta", 1

    pag, _ = bloco(t, "pag")
    if pag:
        n, ev = por_instituicao(pag)
        if n:
            return n, "pagador_instituicao", ev, "alta", len(bancos_em(pag))
        n, ev = primeiro(pag)
        if n:
            return n, "pagador_inicio", ev, "alta", len(bancos_em(pag))

    org, _ = bloco(t, "org")
    if org:
        n, ev = por_instituicao(org)
        if n:
            return n, "origem_instituicao", ev, "alta", len(bancos_em(org))
        n, ev = primeiro(org)
        if n:
            return n, "origem_inicio", ev, "alta", len(bancos_em(org))

    if re.search(r"entre\s+contas\s+correntes\s+bb", t):
        return "BANCO_DO_BRASIL", "entre_contas", "entre contas correntes bb", "alta", 1

    rod = t[-420:]
    b_rod = bancos_em(rod)
    if len(b_rod) == 1:
        return b_rod[0][0], "rodape", b_rod[0][2], "alta", 1

    rec, _ = bloco(t, "rec")
    resto = t
    if rec:
        resto = resto.replace(rec, " ")
    if pag:
        resto = resto.replace(pag, " ")
    n, ev = primeiro(resto)
    if n:
        return n, "miolo", ev, "media", len(bancos_em(resto))

    cab = t[:220]
    b_cab = bancos_em(cab)
    if len(b_cab) == 1:
        return b_cab[0][0], "cabecalho", b_cab[0][2], "media", 1

    if re.search(r"via\s+sispag", t):
        return "BANCO_DO_BRASIL", "sispag", "via sispag", "baixa", 1
    return None, "nenhuma", "", "nenhuma", 0


cache = json.loads(CACHE.read_text(encoding="utf-8"))
com_texto = {k: v for k, v in cache.items() if len(v) >= 40}

cont, nivel, origem_c = Counter(), Counter(), Counter()
sem, dois, itau_baixo, faturas = [], [], [], 0

for chave, t in sorted(com_texto.items()):
    nome = Path(chave).name
    if PADRAO_FATURA.search(t):
        faturas += 1
        continue
    inst, origem, ev, niv, qtd = detectar(t)
    nivel[niv] += 1
    origem_c[origem] += 1
    if inst:
        cont[inst] += 1
        if inst == "ITAU" and origem != "emissor_itau" and len(itau_baixo) < 5:
            itau_baixo.append((nome, origem, ev))
    else:
        sem.append((nome, t[:200]))
    if qtd >= 2 and len(dois) < 6:
        pag, _ = bloco(t, "pag")
        dois.append((nome, inst, origem, pag[:220]))

total = sum(cont.values())
base = total + len(sem)

print("=" * 78)
print("INSTITUICAO DO COMPROVANTE DO CLIENTE - v7")
print("=" * 78)
for k, v in cont.most_common():
    print("  %-20s %4d   %5.1f%%" % (k, v, 100.0 * v / base if base else 0))
print("  %-20s %4d" % ("sem instituicao", len(sem)))
print()
print("  base %d | faturas fora %d | cobertura %.1f%%"
      % (base, faturas, 100.0 * total / base if base else 0))
print()
print("  CONFIANCA")
for k, v in nivel.most_common():
    print("    %-18s %4d" % (k, v))
print()
print("  ORIGEM")
for k, v in origem_c.most_common():
    print("    %-20s %4d" % (k, v))

ESPERADO = {"SANTANDER": 77, "ITAU": 17, "MERCADO_PAGO": 4,
            "SICREDI": 3, "VIACREDI": 1, "CAIXA": 3, "INTER": 4}
print()
print("  TESTES DE SANIDADE")
falhas = 0
for k, esperado in ESPERADO.items():
    obtido = cont.get(k, 0)
    ok = obtido == esperado
    falhas += 0 if ok else 1
    print("    %-16s esperado %3d   obtido %3d   %s"
          % (k, esperado, obtido, "OK" if ok else "FALHOU"))
print("    %-16s %s" % ("VEREDITO",
                        "TODOS PASSARAM" if falhas == 0 else "%d falharam" % falhas))

if itau_baixo:
    print()
    print("  ITAU SEM A ASSINATURA DO EMISSOR (conferir se e legitimo)")
    for nome, origem, ev in itau_baixo:
        print("    %-44s [%-16s] %s" % (nome[:44], origem, ev[:40]))

if dois:
    print()
    print("  BLOCO DO PAGADOR COM 2+ BANCOS DEPOIS DA CORRECAO")
    for nome, inst, origem, bl in dois:
        print("    %-40s -> %-14s [%s]" % (nome[:40], inst, origem))
        print("      %s" % bl.replace("\n", " ")[:200])

if sem:
    print()
    print("  SEM INSTITUICAO (%d)" % len(sem))
    for nome, t in sem:
        print("    %s" % nome)

print()
print("fim. nada foi alterado.")
