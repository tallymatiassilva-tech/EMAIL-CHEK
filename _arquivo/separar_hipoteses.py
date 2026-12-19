"""Separa duas hipoteses para as 755 sem comprovante do cliente.

    H1  FALHA DE IDENTIFICACAO: o PDF esta na pasta, o app nao
        reconheceu o layout e nao gravou caminho_comp_cliente.
    H2  NAO RECEBIDO: o comprovante nao chegou, a pasta nao tem o
        arquivo. Estado normal enquanto o cliente nao paga.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

COMO DECIDE
    Para cada remessa sem comprovante do cliente, resolve a pasta do
    processo (a partir da guia ou do comprovante Jadlog) e lista os PDFs
    que estao la. Cruza com TODOS os caminhos gravados no banco. PDF na
    pasta que nao aparece em nenhuma coluna e H1: arquivo presente,
    vinculo ausente.

    Se o modulo classificador_conteudo existir, ele tambem e aplicado
    nesses PDFs orfaos. Se o classificador disser "comprovante do
    cliente" e o banco estiver vazio, a falha esta no import, nao no
    layout.
"""
import importlib
import os
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

IGNORAR = {".venv", "venv", "__pycache__", ".git", ".idea", ".vscode",
           "node_modules", "exportacoes"}

# tenta carregar o classificador do projeto, sem quebrar se nao existir
classificar = None
for nome_mod in ("classificador_conteudo", "classifier", "classificador"):
    try:
        mod = importlib.import_module(nome_mod)
    except Exception:
        continue
    for fn in ("classificar", "classificar_pdf", "classificar_arquivo",
               "detectar_tipo", "identificar"):
        if hasattr(mod, fn):
            classificar = getattr(mod, fn)
            print("classificador carregado: %s.%s()" % (nome_mod, fn))
            break
    if classificar:
        break
if classificar is None:
    print("classificador nao encontrado: a analise segue sem ele")

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, status, caminho_guia, "
        "caminho_comp_jadlog, caminho_comp_cliente FROM reembolsos "
        "ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]


def p(r, col):
    return (r.get(col) or "").strip()


sem = [r for r in regs if not p(r, "caminho_comp_cliente")]

# raiz do projeto derivada dos caminhos gravados
todos = [p(r, c) for r in regs for c in
         ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente")
         if p(r, c)]
raiz = Path(".")
if todos:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(x) for x in todos]))
        if raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        raiz = Path(".")

vinculados = {Path(x).name.lower() for x in todos}

# pastas de remessa existentes no disco, indexadas pelo nome
pastas_remessa = {}
if raiz.is_dir():
    for d in raiz.rglob("*"):
        if d.is_dir() and d.name.isdigit() and not any(
                parte in IGNORAR for parte in d.parts):
            pastas_remessa.setdefault(d.name, d)

print()
print("=" * 78)
print("CLASSIFICACAO DAS %d SEM COMPROVANTE DO CLIENTE" % len(sem))
print("=" * 78)

h1, h2, sem_pasta = [], [], []
detalhe = []

for r in sem:
    rem = r["numero_remessa"]

    pasta = None
    for col in ("caminho_comp_jadlog", "caminho_guia"):
        if p(r, col):
            cand = Path(p(r, col)).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        pasta = pastas_remessa.get(rem)

    if pasta is None or not pasta.is_dir():
        sem_pasta.append(r)
        detalhe.append((r, "pasta_desconhecida", []))
        continue

    pdfs = [x for x in pasta.glob("*.pdf")
            if not any(parte in IGNORAR for parte in x.parts)]
    orfaos = [x for x in pdfs if x.name.lower() not in vinculados]

    if orfaos:
        h1.append(r)
        detalhe.append((r, "pdf_nao_vinculado", orfaos))
    else:
        h2.append(r)
        detalhe.append((r, "sem_pdf_novo", pdfs))

print("  H1  PDF na pasta, nao vinculado no banco : %4d" % len(h1))
print("  H2  pasta sem PDF novo (nao recebido)    : %4d" % len(h2))
print("  --  pasta nao localizada                 : %4d" % len(sem_pasta))
print("      total                                : %4d" % len(sem))

if h1:
    print()
    print("=" * 78)
    print("H1: O ARQUIVO EXISTE E O BANCO NAO SABE (%d)" % len(h1))
    print("=" * 78)
    print("  %-18s %-20s %s" % ("remessa", "status", "PDF nao vinculado"))
    for r, tipo, orf in [d for d in detalhe if d[1] == "pdf_nao_vinculado"][:30]:
        nomes = ", ".join(x.name[:38] for x in orf[:2])
        print("  %-18s %-20s %s"
              % (r["numero_remessa"], (r.get("status") or "-")[:20], nomes))
    if len(h1) > 30:
        print("  ... e %d outras" % (len(h1) - 30))

    print()
    print("  status dessas %d:" % len(h1))
    for k, v in Counter(r.get("status") or "(vazio)" for r in h1).most_common():
        print("    %-24s %4d" % (k, v))

    if classificar:
        print()
        print("  o que o classificador do projeto diz desses PDFs:")
        cont = Counter()
        exemplos = {}
        for r, _, orf in [d for d in detalhe if d[1] == "pdf_nao_vinculado"]:
            for x in orf[:3]:
                try:
                    res = classificar(str(x))
                except Exception as e:
                    res = "erro: %s" % type(e).__name__
                chave = str(res)[:40]
                cont[chave] += 1
                exemplos.setdefault(chave, (r["numero_remessa"], x.name))
        for k, v in cont.most_common(10):
            rem, nome = exemplos[k]
            print("    %-42s %4d   ex: %s / %s" % (k, v, rem, nome[:26]))

if h2:
    print()
    print("=" * 78)
    print("H2: NAO HA COMPROVANTE NA PASTA (%d)" % len(h2))
    print("=" * 78)
    print("  status dessas %d:" % len(h2))
    for k, v in Counter(r.get("status") or "(vazio)" for r in h2).most_common():
        print("    %-24s %4d" % (k, v))

    so_guia = sum(1 for r in h2
                  if p(r, "caminho_guia") and not p(r, "caminho_comp_jadlog"))
    vazias = sum(1 for r, t, pdfs in detalhe
                 if t == "sem_pdf_novo" and not pdfs)
    print()
    print("  %d tem apenas a guia" % so_guia)
    print("  %d nao tem nenhum PDF na pasta" % vazias)

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
if h1:
    print("  Ha %d remessa(s) com PDF na pasta que o banco nao vinculou." % len(h1))
    print("  Nessas, a hipotese H1 se confirma: o arquivo chegou e nao foi")
    print("  identificado. O numero real de reembolsos pendentes e menor")
    print("  que 755, e a correcao e no import ou no classificador.")
else:
    print("  Nenhuma remessa sem comprovante tem PDF nao vinculado.")
    print("  Para essas 755, H2 se confirma: o comprovante nao chegou.")

if sem_pasta:
    print()
    print("  %d remessa(s) sem pasta localizada ficaram fora da analise." % len(sem_pasta))

print()
print("fim. nada foi alterado.")
