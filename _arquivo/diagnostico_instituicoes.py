"""Diagnostico: instituicao e layout nos comprovantes de cliente.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.
"""
import re
import sys
from collections import Counter, defaultdict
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

try:
    import database as db
except Exception as e:
    raise SystemExit("import database falhou: %s" % e)

BANCOS = {
    "ITAU": [r"ita[uú]\s*unibanco", r"banco\s+ita[uú]", r"\bita[uú]\b"],
    "BANCO_DO_BRASIL": [r"banco\s+do\s+brasil", r"bb\s*tecnologia"],
    "CAIXA": [r"caixa\s+econ[o\u00f4]mica", r"\bcaixa\b"],
    "BRADESCO": [r"bradesco"],
    "SANTANDER": [r"santander"],
    "NUBANK": [r"nubank", r"nu\s+pagamentos"],
    "INTER": [r"banco\s+inter"],
    "C6": [r"\bc6\s*bank\b", r"banco\s+c6"],
    "PICPAY": [r"picpay"],
    "MERCADO_PAGO": [r"mercado\s+pago"],
    "SICOOB": [r"sicoob"],
    "SICREDI": [r"sicredi"],
    "BTG": [r"\bbtg\b"],
    "SAFRA": [r"\bsafra\b"],
    "PAGSEGURO": [r"pagseguro"],
    "NEON": [r"\bneon\b"],
    "ORIGINAL": [r"banco\s+original"],
    "MERCANTIL": [r"banco\s+mercantil"],
}

LAYOUTS = {
    "pix": r"\bpix\b",
    "entre_contas": r"entre\s+contas",
    "ted": r"\bted\b",
    "doc": r"\bdoc\b",
    "transferencia": r"transfer[e\u00ea]ncia",
    "boleto": r"boleto",
    "pagamento_titulo": r"pagamento\s+de\s+t[i\u00ed]tulos",
    "autenticacao": r"autentica[c\u00e7][a\u00e3]o",
}


def texto(caminho):
    try:
        doc = pdf.open(str(caminho))
        t = "\n".join(p.get_text() for p in doc)
        doc.close()
        return t
    except Exception as e:
        return ""


def norm(t):
    t = t.lower()
    t = re.sub(r"\s+", " ", t)
    return t


def achar_instituicoes(t):
    achados = []
    for nome, pats in BANCOS.items():
        for p in pats:
            if re.search(p, t):
                achados.append(nome)
                break
    return achados


def achar_layouts(t):
    return [k for k, p in LAYOUTS.items() if re.search(p, t)]


print("lendo comprovantes de cliente...")
with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, caminho_comp_cliente FROM reembolsos "
        "WHERE caminho_comp_cliente IS NOT NULL AND caminho_comp_cliente <> '' "
        "ORDER BY numero_remessa"
    )
    regs = [dict(x) for x in c.fetchall()]

print("registros no banco: %d" % len(regs))
print("=" * 78)

sem_arquivo = 0
sem_texto = 0
cont_inst = Counter()
cont_layout = Counter()
cont_par = Counter()
por_inst = defaultdict(list)
ambiguos = []

for r in regs:
    p = Path(r["caminho_comp_cliente"])
    if not p.is_file():
        sem_arquivo += 1
        continue
    t = norm(texto(p))
    if len(t.strip()) < 40:
        sem_texto += 1
        continue
    inst = achar_instituicoes(t)
    lay = achar_layouts(t)
    if not inst:
        cont_inst["NAO_IDENTIFICADO"] += 1
    elif len(inst) == 1:
        cont_inst[inst[0]] += 1
        por_inst[inst[0]].append(r["numero_remessa"])
    else:
        cont_inst["+".join(sorted(inst))] += 1
        ambiguos.append((r["numero_remessa"], inst))
    for k in lay or ["layout_indefinido"]:
        cont_layout[k] += 1
    chave = "%s | %s" % (
        inst[0] if len(inst) == 1 else ("+".join(sorted(inst)) if inst else "?"),
        "+".join(sorted(lay)) if lay else "?",
    )
    cont_par[chave] += 1

print()
print("ARQUIVOS")
print("  no banco            : %d" % len(regs))
print("  ausentes no disco   : %d" % sem_arquivo)
print("  sem texto (escaneado): %d" % sem_texto)
print("  analisados          : %d" % (len(regs) - sem_arquivo - sem_texto))

print()
print("INSTITUICOES")
for k, v in cont_inst.most_common():
    print("  %-24s %4d" % (k, v))
print("  total de instituicoes distintas: %d"
      % len([k for k in cont_inst if k not in ("NAO_IDENTIFICADO",) and "+" not in k]))

print()
print("LAYOUTS")
for k, v in cont_layout.most_common():
    print("  %-24s %4d" % (k, v))

print()
print("COMBINACOES INSTITUICAO | LAYOUT (top 25)")
for k, v in cont_par.most_common(25):
    print("  %-46s %4d" % (k, v))

varios = [(i, len(set(por_inst[i]))) for i in por_inst]
if ambiguos:
    print()
    print("COMPROVANTES COM MAIS DE UMA INSTITUICAO (%d)" % len(ambiguos))
    for rem, lst in ambiguos[:20]:
        print("  %s  %s" % (rem, " + ".join(lst)))

print()
print("fim. nada foi alterado.")
