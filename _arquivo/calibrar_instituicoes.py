"""Calibracao: por que 64 comprovantes de cliente ficaram sem instituicao.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

O QUE FAZ
  1. Monta cache do texto de cada comprovante em cache_textos.json, para
     as proximas etapas nao repetirem a leitura de 234 PDFs.
  2. Nos comprovantes sem instituicao, imprime as linhas que revelam o
     banco (banco, bb, conta, agencia, instituicao).
  3. Testa a hipotese "BB = Banco do Brasil" e mede quantos resolve.
  4. Recalcula o layout por prioridade, descartando 'autenticacao',
     que nao e layout e sim campo presente em quase todo comprovante.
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

try:
    import pymupdf as pdf
except ImportError:
    try:
        import fitz as pdf
    except ImportError:
        raise SystemExit("pymupdf/fitz nao instalado")

import database as db

CACHE = Path("cache_textos.json")

BANCOS = {
    "ITAU": [r"ita[uú]\s*unibanco", r"banco\s+ita[uú]"],
    "BANCO_DO_BRASIL": [r"banco\s+do\s+brasil", r"bb\s*tecnologia"],
    "CAIXA": [r"caixa\s+econ[oô]mica"],
    "BRADESCO": [r"bradesco"],
    "SANTANDER": [r"santander"],
    "NUBANK": [r"nubank", r"nu\s+pagamentos"],
    "INTER": [r"banco\s+inter"],
    "C6": [r"\bc6\s*bank\b"],
    "PICPAY": [r"picpay"],
    "MERCADO_PAGO": [r"mercado\s+pago"],
    "SICOOB": [r"sicoob"],
    "SICREDI": [r"sicredi"],
}

# hipotese a testar: 'BB' isolado, corroborado por contexto bancario
BB_ALIAS = [
    r"entre\s+contas\s+correntes\s+bb",
    r"\bbb\b",
    r"banco\s+do\s+brasil\s+s/?a",
]

# layout agora e excludente, por prioridade. 'autenticacao' saiu:
# nao e layout, e campo comum a quase todo comprovante.
LAYOUT_PRIORIDADE = [
    ("entre_contas", r"entre\s+contas"),
    ("pix", r"\bpix\b"),
    ("ted", r"\bted\b"),
    ("doc", r"\bdoc\b"),
    ("transferencia", r"transfer[eê]ncia"),
]

PISTA = re.compile(
    r"banco|bb\b|caixa|santander|ita[uú]|bradesco|inter|sicredi|sicoob"
    r"|nu\s*pagamentos|nubank|mercado\s*pago|picpay|ag[eê]ncia|conta\s+corrente"
)


def ler(p):
    try:
        d = pdf.open(str(p))
        t = "\n".join(pg.get_text() for pg in d)
        d.close()
        return t
    except Exception:
        return ""


def norm(t):
    return re.sub(r"\s+", " ", t.lower()).strip()


def carregar():
    if CACHE.is_file():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def salvar(c):
    CACHE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")


def inst_de(t):
    return [n for n, pats in BANCOS.items() if any(re.search(p, t) for p in pats)]


def layout_de(t):
    for nome, pat in LAYOUT_PRIORIDADE:
        if re.search(pat, t):
            return nome
    return "indefinido"


cache = carregar()

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, caminho_comp_cliente FROM reembolsos "
        "WHERE caminho_comp_cliente IS NOT NULL AND caminho_comp_cliente <> '' "
        "ORDER BY numero_remessa"
    )
    regs = [dict(x) for x in c.fetchall()]

print("comprovantes: %d   cache atual: %d" % (len(regs), len(cache)))
print("lendo os que faltam no cache...")

for i, r in enumerate(regs, 1):
    p = Path(r["caminho_comp_cliente"])
    chave = str(p)
    if chave in cache or not p.is_file():
        continue
    cache[chave] = norm(ler(p))
    if i % 50 == 0:
        salvar(cache)
        print("  ... %d de %d" % (i, len(regs)))

salvar(cache)
print("cache gravado: %d termos" % len(cache))

sem_texto = 0
c_inst = Counter()
c_lay = Counter()
nao_ident = []
bb_resolvidos = 0

for r in regs:
    t = cache.get(str(Path(r["caminho_comp_cliente"])), "")
    if len(t) < 40:
        sem_texto += 1
        continue
    inst = inst_de(t)
    lay = layout_de(t)
    c_lay[lay] += 1
    if not inst:
        if any(re.search(p, t) for p in BB_ALIAS):
            bb_resolvidos += 1
            c_inst["BANCO_DO_BRASIL (via alias BB)"] += 1
        else:
            c_inst["AINDA SEM INSTITUICAO"] += 1
            nao_ident.append((r["numero_remessa"], t))
    elif len(inst) == 1:
        c_inst[inst[0]] += 1
    else:
        c_inst["+".join(sorted(inst))] += 1

print()
print("=" * 78)
print("SEM TEXTO (escaneados) : %d" % sem_texto)
print("HIPOTESE BB resolve    : %d comprovante(s)" % bb_resolvidos)
print("=" * 78)

print()
print("INSTITUICOES COM A HIPOTESE APLICADA")
for k, v in c_inst.most_common():
    print("  %-36s %4d" % (k, v))

print()
print("LAYOUT POR PRIORIDADE (autenticacao descartada)")
for k, v in c_lay.most_common():
    print("  %-20s %4d" % (k, v))

if nao_ident:
    print()
    print("=" * 78)
    print("AINDA SEM INSTITUICAO: %d. Pistas de texto:" % len(nao_ident))
    print("=" * 78)
    for rem, t in nao_ident[:15]:
        print()
        print("--- %s" % rem)
        mostradas = 0
        for linha in t.split("\n"):
            linha = linha.strip()
            if not linha or len(linha) > 120:
                continue
            if PISTA.search(linha):
                print("      %s" % linha[:110])
                mostradas += 1
                if mostradas >= 4:
                    break
        if mostradas == 0:
            print("      (nenhuma pista) inicio: %s" % t[:100])

print()
print("fim. nada foi alterado. cache: %s" % CACHE.name)
