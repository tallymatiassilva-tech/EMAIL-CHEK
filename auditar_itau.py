"""Auditoria do ITAU: quantos tem a assinatura e o que foi feito deles.

Usa cache_textos.json. NAO le PDF, NAO grava no banco, NAO altera nada.

PERGUNTA QUE RESPONDE
    A deteccao fechou 12 ITAU. O limite de 15 que eu usei era chute, nao
    fato. Este script minutou a questao:
      - quantos comprovantes TEM assinatura do Itau no texto?
      - todos eles foram classificados como ITAU?
      - se algum nao foi, para onde foi e por que?

    Se os 187 contiverem exatamente 12 com assinatura Itau, o numero 12
    e o correto e o limite 15 estava errado. Se houver mais, aqui aparece
    qual regra roubou cada um.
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

# Mesma deteccao da v6, para o resultado ser comparavel
MARCA_PAG = ["dados do pagador", "dados de quem esta pagando",
             "dados de quem está pagando", "quem pagou", "pagador pagador"]
MARCA_REC = ["dados do recebedor", "quem recebeu", "recebedor recebedor"]
MARCA_ORG = ["origem e destino"]
TETO, JANELA_GRUPO, FOLGA_FIM = 520, 40, 20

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

# Assinatura FORTE do Itau: so o emissor tem isso.
ITAU_FORTE = [
    (r"4090\s*1685", "central 40901685"),
    (r"www\.itau\.com\.br", "dominio itau.com.br"),
    (r"0800\s*570\s*0011", "ouvidoria 0800 570 0011"),
    (r"ita[uú]\s*unibanco", "itau unibanco"),
]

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
    pag, _ = bloco(t, "pag")
    if pag:
        n, ev = por_instituicao(pag)
        if n:
            return n, "pagador_instituicao"
        n, ev = primeiro(pag)
        if n:
            return n, "pagador_inicio"
    org, _ = bloco(t, "org")
    if org:
        n, ev = por_instituicao(org)
        if n:
            return n, "origem_instituicao"
        n, ev = primeiro(org)
        if n:
            return n, "origem_inicio"
    if re.search(r"entre\s+contas\s+correntes\s+bb", t):
        return "BANCO_DO_BRASIL", "entre_contas"
    rod = t[-420:]
    b_rod = bancos_em(rod)
    if len(b_rod) == 1:
        return b_rod[0][0], "rodape"
    rec, _ = bloco(t, "rec")
    resto = t
    if rec:
        resto = resto.replace(rec, " ")
    if pag:
        resto = resto.replace(pag, " ")
    n, ev = primeiro(resto)
    if n:
        return n, "miolo"
    cab = t[:220]
    b_cab = bancos_em(cab)
    if len(b_cab) == 1:
        return b_cab[0][0], "cabecalho"
    if re.search(r"via\s+sispag", t):
        return "BANCO_DO_BRASIL", "sispag"
    return None, "nenhuma"


def assinatura_itau(t):
    achadas = []
    for pat, rot in ITAU_FORTE:
        m = re.search(pat, t)
        if m:
            achadas.append(rot)
    return achadas


cache = json.loads(CACHE.read_text(encoding="utf-8"))
com_texto = {k: v for k, v in cache.items() if len(v) >= 40}

com_sig, sem_sig = [], []
faturas = 0

for chave, t in sorted(com_texto.items()):
    nome = Path(chave).name
    if PADRAO_FATURA.search(t):
        faturas += 1
        continue
    inst, origem = detectar(t)
    sig = assinatura_itau(t)
    if sig:
        com_sig.append((nome, inst, origem, sig, t))
    else:
        sem_sig.append((nome, inst))

print("=" * 78)
print("AUDITORIA DO ITAU")
print("=" * 78)
print("  comprovantes analisados        : %d" % (len(com_sig) + len(sem_sig)))
print("  faturas fora                   : %d" % faturas)
print("  com assinatura do Itau no texto: %d" % len(com_sig))
print()

c_dest = Counter(inst for _, inst, _, _, _ in com_sig)
print("  PARA ONDE FORAM OS QUE TEM ASSINATURA")
for k, v in c_dest.most_common():
    print("    %-16s %4d" % (k or "(nenhum)", v))

desviados = [x for x in com_sig if x[1] != "ITAU"]
if desviados:
    print()
    print("=" * 78)
    print("DESVIADOS: TEM ASSINATURA ITAU MAS NAO FORAM CLASSIFICADOS (%d)"
          % len(desviados))
    print("=" * 78)
    for nome, inst, origem, sig, t in desviados:
        print()
        print("  %s" % nome)
        print("    classificado como : %s  (regra: %s)" % (inst, origem))
        print("    assinaturas itau  : %s" % ", ".join(sig))
        rod = t[-420:]
        b_rod = bancos_em(rod)
        print("    bancos no rodape  : %s"
              % (", ".join(n for n, _, _ in b_rod) or "(nenhum)"))
        pag, _ = bloco(t, "pag")
        if pag:
            print("    bloco do pagador  : %s" % pag.replace("\n", " ")[:150])
else:
    print()
    print("  Nenhum desvio: todos os comprovantes que trazem assinatura do")
    print("  Itau foram classificados como ITAU.")

print()
print("=" * 78)
print("O QUE ISSO DECIDE")
print("=" * 78)
if len(com_sig) == c_dest.get("ITAU", 0):
    print("  A assinatura do Itau aparece em %d comprovantes e TODOS foram" % len(com_sig))
    print("  classificados como ITAU. O numero correto e %d, e o limite 15" % len(com_sig))
    print("  que eu usei estava errado. A deteccao esta fechada.")
else:
    print("  Ha %d comprovante(s) com assinatura do Itau classificados como" % len(desviados))
    print("  outro banco. Os blocos acima mostram qual regra roubou cada um.")

print()
print("fim. nada foi alterado.")
