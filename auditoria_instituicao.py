"""Gera auditoria em CSV dos comprovantes do cliente.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.
O unico arquivo criado e auditoria_instituicao.csv.

PARA QUE SERVE
    Tres versoes de regex falharam por falta de evidencia sobre os
    layouts reais. Este CSV mostra, para cada comprovante, o texto de
    cada zona do documento e qual banco aparece em cada uma. Lendo 20
    linhas da para fechar a regra certa em uma versao, sem adivinhar.

COMO LER O CSV
    Uma linha por comprovante. Compare a coluna "bancos_no_texto" com
    "detectado". Onde discordar, veja em qual zona o banco certo aparece:
      banco no cabecalho, banco no bloco do pagador, banco no rodape.
    Anote o padrao e me diga. Nao precisa preencher nada no arquivo.

ABRE NO EXCEL
    Separador ";" e BOM utf-8, para abrir com acento correto.
"""
import csv
import json
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CACHE = Path("cache_textos.json")
if not CACHE.is_file():
    raise SystemExit("cache_textos.json nao existe.")

SAIDA = Path("auditoria_instituicao.csv")

BANCOS = {
    "ITAU": [r"4090\s*1685", r"www\.itau\.com\.br", r"ita[uú]\s*unibanco",
             r"\bbco\s+ita[uú]", r"banco\s+ita[uú]"],
    "BANCO_DO_BRASIL": [r"entre\s+contas\s+correntes\s+bb", r"bb\s*tecnologia",
                        r"banco\s+do\s+brasil", r"\bbco\s+do\s+brasil"],
    "CAIXA": [r"caixa\s+econ[oô]mica"],
    "BRADESCO": [r"bradesco"],
    "SANTANDER": [r"santander"],
    "NUBANK": [r"nubank"],
    "INTER": [r"banco\s+inter", r"\bbco\s+inter"],
    "PICPAY": [r"picpay"],
    "MERCADO_PAGO": [r"mercado\s+pago"],
    "SICREDI": [r"sicredi"],
    "SICOOB": [r"sicoob"],
    "VIACREDI": [r"viacredi"],
    "CRESOL": [r"cresol"],
}

MARCADORES = [
    "dados do pagador", "dados de quem esta pagando",
    "dados de quem está pagando", "quem pagou", "pagador pagador",
    "dados do recebedor", "quem recebeu", "recebedor recebedor",
    "origem e destino", "instituição", "instituicao",
]

PADRAO_FATURA = re.compile(
    r"invoice\s+jadlog|n[ºo°]\s*da\s*fatura"
    r"|presta[cç][aã]o\s+de\s+servi[cç]os\s+de\s+transp"
)


def bancos_em(texto):
    """Todos os bancos presentes, com a posicao do primeiro match."""
    out = []
    for nome, pats in BANCOS.items():
        for p in pats:
            m = re.search(p, texto)
            if m:
                out.append((nome, m.start()))
                break
    return sorted(out, key=lambda x: x[1])


def nomes(texto):
    return "|".join(n for n, _ in bancos_em(texto))


def zona(texto, ini, tam=320):
    return texto[ini:ini + tam] if ini >= 0 else ""


def marcadores(texto):
    partes = []
    for m in MARCADORES:
        i = texto.find(m)
        while i >= 0:
            partes.append("%s@%d" % (m, i))
            i = texto.find(m, i + 1)
    return " | ".join(partes[:12])


cache = json.loads(CACHE.read_text(encoding="utf-8"))
com_texto = {k: v for k, v in cache.items() if len(v) >= 40}

linhas = []
faturas = 0

for chave, t in sorted(com_texto.items(), key=lambda x: Path(x[0]).name.lower()):
    nome = Path(chave).name
    if PADRAO_FATURA.search(t):
        faturas += 1
        continue

    todos = bancos_em(t)
    i_pag = min([t.find(m) for m in
                 ("dados do pagador", "dados de quem esta pagando",
                  "dados de quem está pagando", "quem pagou", "pagador pagador")
                 if t.find(m) >= 0] or [-1])
    i_rec = min([t.find(m) for m in
                 ("dados do recebedor", "quem recebeu", "recebedor recebedor")
                 if t.find(m) >= 0] or [-1])
    i_org = t.find("origem e destino")

    det = todos[0][0] if todos else ""
    if i_pag >= 0 and i_org >= 0:
        zona_pref = i_pag if i_pag < i_org else i_org
    else:
        zona_pref = i_pag if i_pag >= 0 else i_org

    linhas.append({
        "arquivo": nome,
        "bancos_no_texto": nomes(t),
        "detectado_v4": det,
        "tem_bloco_pagador": "SIM" if i_pag >= 0 else "NAO",
        "tem_bloco_recebedor": "SIM" if i_rec >= 0 else "NAO",
        "tem_origem_destino": "SIM" if i_org >= 0 else "NAO",
        "bancos_no_cabecalho": nomes(t[:300]),
        "bancos_no_bloco_pagador": nomes(zona(t, i_pag, 400)),
        "bancos_no_bloco_recebedor": nomes(zona(t, i_rec, 300)),
        "bancos_no_rodape": nomes(t[-340:]),
        "marcadores": marcadores(t),
        "trecho_pagador": zona(t, i_pag, 300).replace("\n", " "),
        "trecho_recebedor": zona(t, i_rec, 260).replace("\n", " "),
        "cabecalho": t[:220].replace("\n", " "),
        "rodape": t[-220:].replace("\n", " "),
    })

campos = list(linhas[0].keys()) if linhas else []
with SAIDA.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
    w.writeheader()
    w.writerows(linhas)

print("comprovantes no CSV : %d" % len(linhas))
print("faturas excluidas   : %d" % faturas)
print("arquivo gerado      : %s" % SAIDA.resolve())
print()

# resumo por zona, para leitura rapida
from collections import Counter
c_cab = Counter(l["bancos_no_cabecalho"] for l in linhas)
c_pag = Counter(l["bancos_no_bloco_pagador"] for l in linhas)
c_rec = Counter(l["bancos_no_bloco_recebedor"] for l in linhas)

print("BANCO VISTO NO CABECALHO (primeiros 300 chars)")
for k, v in c_cab.most_common(8):
    print("  %-46s %4d" % (k or "(nenhum)", v))
print()
print("BANCO VISTO NO BLOCO DO PAGADOR")
for k, v in c_pag.most_common(8):
    print("  %-46s %4d" % (k or "(sem bloco)", v))
print()
print("BANCO VISTO NO BLOCO DO RECEBEDOR")
for k, v in c_rec.most_common(8):
    print("  %-46s %4d" % (k or "(sem bloco)", v))
print()
print("fim. nada foi alterado alem de %s" % SAIDA.name)
