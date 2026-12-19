"""Conferencia final antes de gravar instituicao no banco.

Usa cache_textos.json. NAO le PDF, NAO grava no banco, NAO altera nada.

PARA QUE SERVE
    A deteccao chegou a 100%, mas 76 dos 187 vieram de evidencia fraca
    (nome de banco no miolo, 73, e "via sispag", 3). Este script mostra
    ONDE cada evidencia foi encontrada, para separar acerto de falso
    positivo antes de a coluna existir no banco.

    Caso especial dos 4 MERCADO_PAGO: na versao anterior eram ambiguos
    com BANCO_DO_BRASIL. Agora aparecem sozinhos porque o bloco do
    recebedor foi excluido da busca. Aqui o bloco do pagador e impresso
    inteiro para confirmar de quem e o banco.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CACHE = Path("cache_textos.json")
if not CACHE.is_file():
    raise SystemExit("cache_textos.json nao existe.")

EMISSOR = [
    ("ITAU", [r"4090\s*1685", r"www\.itau\.com\.br", r"ita[uú]\s*unibanco"]),
    ("BANCO_DO_BRASIL", [r"entre\s+contas\s+correntes\s+bb", r"bb\s*tecnologia"]),
    ("CAIXA", [r"caixa\s+econ[oô]mica\s+federal"]),
    ("BRADESCO", [r"bradesco"]),
    ("SANTANDER", [r"santander"]),
    ("NUBANK", [r"nubank", r"nu\s+pagamentos"]),
    ("INTER", [r"banco\s+inter"]),
    ("C6", [r"\bc6\s*bank\b"]),
    ("PICPAY", [r"picpay"]),
    ("MERCADO_PAGO", [r"mercado\s+pago"]),
    ("SICOOB", [r"sicoob"]),
    ("SICREDI", [r"sicredi"]),
    ("VIACREDI", [r"viacredi"]),
    ("CRESOL", [r"cresol"]),
    ("UNICRED", [r"unicred"]),
    ("BANRISUL", [r"banrisul"]),
    ("SAFRA", [r"\bsafra\b"]),
]

MIOLO = [
    ("ITAU", [r"banco\s+ita[uú]", r"ita[uú]\s*unibanco"]),
    ("BANCO_DO_BRASIL", [r"banco\s+do\s+brasil"]),
    ("CAIXA", [r"caixa\s+econ[oô]mica"]),
    ("BRADESCO", [r"bradesco"]),
    ("SANTANDER", [r"santander"]),
    ("INTER", [r"banco\s+inter"]),
    ("SICREDI", [r"sicredi"]),
    ("SICOOB", [r"sicoob"]),
    ("MERCADO_PAGO", [r"mercado\s+pago"]),
]

PADRAO_SISPAG = r"via\s+sispag"
PADRAO_FATURA = re.compile(
    r"invoice\s+jadlog|n[ºo°]\s*da\s*fatura"
    r"|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp"
)


def zonas(t):
    cab = t[:300]
    rod = t[-320:]
    i_rec = t.find("dados do recebedor")
    i_pag = t.find("dados do pagador")
    if i_rec >= 0 and i_pag >= 0 and i_rec > i_pag:
        miolo = t[i_pag:i_rec] + " " + t[i_rec + 200:]
    else:
        miolo = t
    return cab, miolo, rod


def casar(texto, tabela):
    for nome, pats in tabela:
        for p in pats:
            m = re.search(p, texto)
            if m:
                return nome, m.group(0), m.start(), len(texto)
    return None, "", -1, len(texto)


def detectar(t):
    cab, miolo, rod = zonas(t)
    e1, ev1, _, _ = casar(cab, EMISSOR)
    e2, ev2, _, _ = casar(rod, EMISSOR)
    emis = {x for x in (e1, e2) if x}
    if len(emis) == 1:
        return emis.pop(), "emissor", (ev1 or ev2), "alta", t
    if len(emis) > 1:
        return None, "conflito", "", "conflito", t
    m, evm, pos, tam = casar(miolo, MIOLO)
    if m:
        ini = max(0, pos - 90)
        fim = min(tam, pos + len(evm) + 120)
        return m, "miolo", miolo[ini:fim], "media", t
    if re.search(PADRAO_SISPAG, t):
        return "BANCO_DO_BRASIL", "sispag", "via sispag", "baixa", t
    return None, "nenhuma", "", "nenhuma", t


def bloco_pagador(t):
    i = t.find("dados do pagador")
    j = t.find("dados do recebedor")
    if i >= 0 and j > i:
        return t[i:j]
    if i >= 0:
        return t[i:i + 420]
    k = t.find("dados de quem est")
    if k >= 0:
        return t[k:k + 420]
    return ""


cache = json.loads(CACHE.read_text(encoding="utf-8"))
com_texto = {k: v for k, v in cache.items() if len(v) >= 40}

por_inst_nivel = defaultdict(Counter)
fracos = defaultdict(list)
mp = []

for chave, t in sorted(com_texto.items()):
    nome = Path(chave).name
    if PADRAO_FATURA.search(t):
        continue
    inst, origem, evid, nivel, texto = detectar(t)
    if not inst:
        continue
    por_inst_nivel[inst][nivel] += 1
    if nivel in ("media", "baixa"):
        fracos[inst].append((nome, origem, evid))
    if inst == "MERCADO_PAGO":
        mp.append((nome, texto))

print("=" * 78)
print("INSTITUICAO x NIVEL DE EVIDENCIA")
print("=" * 78)
print("  %-18s %7s %7s %7s" % ("instituicao", "alta", "media", "baixa"))
for inst, cont in sorted(por_inst_nivel.items(),
                         key=lambda x: -sum(x[1].values())):
    print("  %-18s %7d %7d %7d"
          % (inst, cont["alta"], cont["media"], cont["baixa"]))

print()
print("=" * 78)
print("MERCADO_PAGO: BLOCO DO PAGADOR (%d)" % len(mp))
print("=" * 78)
for nome, t in mp:
    pag = bloco_pagador(t)
    print()
    print("--- %s" % nome)
    if pag:
        print("    BLOCO PAGADOR: %s" % pag[:400])
    else:
        print("    (sem bloco pagador identificado)")
    m = re.search(r"mercado\s+pago", t)
    if m:
        ini = max(0, m.start() - 200)
        fim = min(len(t), m.end() + 200)
        print("    ONDE APARECE 'mercado pago':")
        print("      ...%s..." % t[ini:fim])

print()
print("=" * 78)
print("EVIDENCIA DE CONFIANCA MEDIA E BAIXA (2 exemplos por instituicao)")
print("=" * 78)
for inst in sorted(fracos, key=lambda i: -len(fracos[i])):
    print()
    print("--- %s (%d casos)" % (inst, len(fracos[inst])))
    for nome, origem, evid in fracos[inst][:2]:
        print("    %s  [%s]" % (nome, origem))
        print("      ...%s..." % evid.replace("\n", " ")[:260])

print()
print("fim. nada foi alterado.")
