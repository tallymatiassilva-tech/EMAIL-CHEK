"""Fechamento: instituicao final dos comprovantes do cliente.

Usa cache_textos.json. NAO le PDF, NAO grava no banco, NAO altera nada.

TRES CORRECOES EM RELACAO A RODADA ANTERIOR

1. ITAU PELO RODAPE
   O rodape "40901685 / www.itau.com.br/empresas" apareceu em 16 dos 23
   e em nenhum outro comprovante. Assinatura exclusiva, entra na lista.

2. "instituicao: bco do brasil" NAO IDENTIFICA O CLIENTE
   No layout "dados do pagador / dados do recebedor", o campo instituicao
   fica dentro do bloco do RECEBEDOR. Nesses comprovantes o recebedor e a
   Jadlog, que recebe no BB. Logo, o valor e sempre o banco da Jadlog e
   nao diz nada sobre o cliente. Este script NAO usa esse campo para
   instituicao do cliente - apenas registra quantos comprovantes o tem,
   como informacao.

3. FATURA NAO E COMPROVANTE
   Comprovante com "invoice jadlog logistica" e CNPJ 04.884.082 e fatura
   emitida pela Jadlog, nao pagamento do cliente. Este script separa
   esses casos para nao contaminarem a estatistica.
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
    raise SystemExit("cache_textos.json nao existe. Rode calibrar_instituicoes.py antes.")

cache = json.loads(CACHE.read_text(encoding="utf-8"))

# ---------------------------------------------------------------- instituicoes
# Ordem importa: a primeira que casar vence.
ASSINATURAS = [
    ("ITAU", r"4090\s*1685"),
    ("ITAU", r"ita[uú]\s*unibanco"),
    ("ITAU", r"banco\s+ita[uú]"),
    ("BANCO_DO_BRASIL", r"banco\s+do\s+brasil"),
    ("BANCO_DO_BRASIL", r"bb\s*tecnologia"),
    ("BANCO_DO_BRASIL", r"entre\s+contas\s+correntes\s+bb"),
    ("CAIXA", r"caixa\s+econ[oô]mica"),
    ("BRADESCO", r"bradesco"),
    ("SANTANDER", r"santander"),
    ("NUBANK", r"nubank"),
    ("INTER", r"banco\s+inter"),
    ("C6", r"\bc6\s*bank\b"),
    ("PICPAY", r"picpay"),
    ("MERCADO_PAGO", r"mercado\s+pago"),
    ("SICOOB", r"sicoob"),
    ("SICREDI", r"sicredi"),
    ("VIACREDI", r"viacredi"),
    ("CRESOL", r"cresol"),
    ("AILOS", r"\bailos\b"),
    ("UNICRED", r"unicred"),
    ("BANRISUL", r"banrisul"),
    ("SAFRA", r"\bsafra\b"),
]

PADRAO_FATURA = re.compile(
    r"invoice\s+jadlog|nf\s*da\s*fatura|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp"
)
CNPJ_JADLOG = "04.884.082/0001-35"

PADRAO_INSTITUICAO_ROTULO = re.compile(r"institui[cç][aã]o\s*:?\s*([a-z0-9\.\s]{4,40})")


def instituicao(t):
    for nome, pat in ASSINATURAS:
        if re.search(pat, t):
            return nome
    return None


com_texto = {k: v for k, v in cache.items() if len(v) >= 40}

c_inst = Counter()
faturas = []
sem_inst = []
cont_recebedor_bb = 0

for chave, t in sorted(com_texto.items()):
    nome = Path(chave).name
    if PADRAO_FATURA.search(t):
        faturas.append((nome, t))
        continue
    if CNPJ_JADLOG in t and "comprovante" not in t and "pagamento" not in t:
        faturas.append((nome, t))
        continue
    inst = instituicao(t)
    if inst:
        c_inst[inst] += 1
        if re.search(r"institui[cç][aã]o\s*:?\s*bco\s+do\s+brasil", t):
            cont_recebedor_bb += 1
    else:
        sem_inst.append((nome, t))

print("=" * 78)
print("INSTITUICAO DO COMPROVANTE DO CLIENTE")
print("=" * 78)
total_inst = sum(c_inst.values())
for k, v in c_inst.most_common():
    print("  %-22s %4d   %5.1f%%" % (k, v, 100.0 * v / total_inst if total_inst else 0))
print("  %-22s %4d" % ("sem instituicao", len(sem_inst)))
print()
print("  comprovantes com texto       : %d" % len(com_texto))
print("  faturas da Jadlog (separadas): %d" % len(faturas))
print("  identificados                : %d" % total_inst)
if total_inst:
    print("  cobertura sobre os nao-fatura: %5.1f%%"
          % (100.0 * total_inst / (total_inst + len(sem_inst))))

print()
print("  ATENCAO: %d comprovantes trazem 'instituicao: bco do brasil'" % cont_recebedor_bb)
print("  dentro do bloco do RECEBEDOR. E o banco da Jadlog, nao do cliente.")
print("  Por isso esse campo NAO foi usado como instituicao do pagador.")

if faturas:
    print()
    print("=" * 78)
    print("FATURAS DA JADLOG GRAVADAS COMO COMPROVANTE DO CLIENTE (%d)" % len(faturas))
    print("=" * 78)
    for nome, t in faturas:
        print("  %s" % nome)
        m = re.search(r"n[ºo°]\s*da\s*fatura\s*(\d+)", t)
        if m:
            print("      fatura: %s" % m.group(1))
    print()
    print("  Esses arquivos nao sao comprovante de pagamento do cliente.")
    print("  Precisam sair de caminho_comp_cliente e voltar para revisao.")

if sem_inst:
    print()
    print("=" * 78)
    print("AINDA SEM INSTITUICAO (%d)" % len(sem_inst))
    print("=" * 78)
    for nome, t in sem_inst:
        print()
        print("--- %s" % nome)
        print("    inicio: %s" % t[:220])
        print("    fim   : %s" % t[-220:])

print()
print("fim. nada foi alterado.")
