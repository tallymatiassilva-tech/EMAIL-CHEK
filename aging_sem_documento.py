"""Aging das pastas sem documento. Leitura apenas, nao altera nada.

O QUE ESTE SCRIPT RESPONDE
    Das 989 remessas, algumas nao tem nenhum PDF localizavel. Elas se
    dividem em dois mundos muito diferentes:
      (a) a pasta existe e tem PDF que o banco nao vinculou
          -> falha de importacao. Ha documento, o vinculo se perdeu.
      (b) a pasta nao existe, esta vazia ou so tem imagem
          -> nao veio documento. Falha de origem, fora do app.
    O aging separa os dois e mostra ha quanto tempo estao paradas.

COMO EVITA SUPOSICAO
    - descobre as colunas de data no PRAGMA e imprime quais existem
    - nao assume nome de pasta: deriva da raiz dos caminhos gravados
    - usa a data do sistema de arquivos como segunda fonte, para nao
      depender so do banco
    - classifica os PDFs da pasta para dizer se algum era guia ou
      comprovante que deveria ter sido vinculado

USO
    python aging_sem_documento.py
    python aging_sem_documento.py --csv    # grava _aging_sem_documento.csv
"""
import csv
import importlib
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

GRAVAR = "--csv" in sys.argv
IGNORAR = {".venv", "venv", "__pycache__", ".git", "exportacoes",
           "_backups", "backups", "_lixeira", "_quarentena"}
TETO_CLASSIFICAR = 8


def norm(v):
    return (v or "").strip()


def data_iso(v):
    if not v:
        return None
    s = str(v).strip()
    for corte in (19, 10):
        try:
            return datetime.fromisoformat(s[:corte])
        except ValueError:
            continue
    return None


def dias_desde(d):
    if d is None:
        return None
    return (datetime.now() - d).days


def faixa(n):
    if n is None:
        return "sem data"
    if n <= 7:
        return "0-7 dias"
    if n <= 30:
        return "8-30 dias"
    if n <= 60:
        return "31-60 dias"
    if n <= 90:
        return "61-90 dias"
    return "mais de 90 dias"


# ---------------------------------------------------------------- esquema
with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    colunas = [dict(r) for r in c.fetchall()]

nomes = [c["name"] for c in colunas]
print("=" * 78)
print("ESQUEMA")
print("=" * 78)
print("  colunas de data encontradas:")
achadas = []
for c in colunas:
    n = c["name"].lower()
    if "data" in n or "dt" in n or n.endswith("_em"):
        achadas.append(c["name"])
        print("    %-30s %s" % (c["name"], c["type"]))
if not achadas:
    print("    (nenhuma)")

# Prioridade: entrada/importacao > atualizacao. Atualizacao muda a cada
# toque e mediria "ha quanto tempo alguem mexeu", nao "ha quanto tempo
# a remessa chegou".
COL_DATA = None
for preferida in ("data_entrada", "data_importacao", "data_processamento",
                  "data_cadastro", "data_atualizacao"):
    if preferida in nomes:
        COL_DATA = preferida
        break
if COL_DATA is None and achadas:
    COL_DATA = achadas[0]

print()
print("  coluna usada para aging : %s" % (COL_DATA or "(nenhuma; uso o disco)"))

# ---------------------------------------------------------------- coleta
pedidas = ["numero_remessa", "status", "cliente", "valor_guia",
           "caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"]
if COL_DATA:
    pedidas.append(COL_DATA)
pedidas = [c for c in pedidas if c in nomes]

with db.cursor() as c:
    c.execute("SELECT %s FROM reembolsos ORDER BY numero_remessa"
              % ", ".join(pedidas))
    regs = [dict(r) for r in c.fetchall()]

print("  remessas lidas         : %d" % len(regs))

# ---------------------------------------------------------------- raiz
todos = [norm(r.get(c)) for r in regs
         for c in ("caminho_guia", "caminho_comp_jadlog",
                   "caminho_comp_cliente")]
todos = [x for x in todos if x]

raiz = Path(".")
if todos:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(x) for x in todos]))
        if raiz.suffix or raiz.is_file():
            raiz = raiz.parent
    except ValueError:
        pass
print("  raiz das pastas        : %s" % raiz)

pastas_idx = {}
if raiz.is_dir():
    for d in raiz.rglob("*"):
        if d.is_dir() and not any(x in IGNORAR for x in d.parts):
            pastas_idx.setdefault(d.name, d)

# ---------------------------------------------------------------- mod
testar = None
try:
    mod = importlib.import_module("document_classifier")
    testar = mod.classificar
except Exception:
    print("  classificador          : indisponivel (so nome de arquivo)")

# ---------------------------------------------------------------- analise
sem_pdf = []
cont = Counter()

for r in regs:
    caminhos = [norm(r.get(c)) for c in ("caminho_guia",
                                         "caminho_comp_jadlog",
                                         "caminho_comp_cliente")]
    caminhos = [x for x in caminhos if x]

    pdfs_vinculados = [x for x in caminhos
                       if Path(x).is_file() and Path(x).suffix.lower() == ".pdf"]
    if pdfs_vinculados:
        cont["PDF_VINCULADO_EXISTE"] += 1
        continue

    pasta = None
    for x in caminhos:
        p = Path(x).parent
        if p.is_dir():
            pasta = p
            break
    if pasta is None:
        pasta = pastas_idx.get(r["numero_remessa"])

    if pasta is None or not pasta.is_dir():
        cont["PASTA_NAO_LOCALIZADA"] += 1
        sem_pdf.append((r, caminhos, None, "PASTA NAO LOCALIZADA", [], []))
        continue

    arquivos = [x for x in pasta.iterdir() if x.is_file()
                and not x.name.startswith(".")]
    pdfs = [x for x in arquivos if x.suffix.lower() == ".pdf"]
    imagens = [x for x in arquivos if x.suffix.lower() in
               (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif")]

    if not arquivos:
        situacao = "PASTA VAZIA"
        cont["PASTA_VAZIA"] += 1
    elif not pdfs and imagens:
        situacao = "SO IMAGEM (sem PDF)"
        cont["SO_IMAGEM"] += 1
    elif not pdfs:
        situacao = "SO ARQUIVO NAO PDF"
        cont["SO_NAO_PDF"] += 1
    else:
        situacao = "PDF NA PASTA SEM VINCULO"
        cont["PDF_SEM_VINCULO"] += 1

    # quais tipos existem na pasta, para saber se havia documento real
    tipos = []
    if testar is not None:
        for x in pdfs[:TETO_CLASSIFICAR]:
            try:
                res = testar(x)
                tipos.append(str(res[0] if isinstance(res, tuple) else res))
            except Exception:
                tipos.append("ERRO")
    sem_pdf.append((r, caminhos, pasta, situacao, [x.name for x in pdfs], tipos))

# ---------------------------------------------------------------- relatorio
print()
print("=" * 78)
print("UNIVERSO")
print("=" * 78)
for k, v in cont.most_common():
    print("  %-30s %4d" % (k, v))
print("  %-30s %4d" % ("TOTAL", sum(cont.values())))
print()
print("  remessas sem PDF localizavel: %d" % len(sem_pdf))

if not sem_pdf:
    print()
    print("  Nada a investigar. fim.")
    raise SystemExit(0)

print()
print("=" * 78)
print("AGING DAS %d SEM DOCUMENTO" % len(sem_pdf))
print("=" * 78)

linhas = []
for r, caminhos, pasta, situacao, pdfs, tipos in sem_pdf:
    d_banco = data_iso(r.get(COL_DATA)) if COL_DATA else None
    d_disco = None
    if pasta is not None and pasta.is_dir():
        try:
            marcas = [x.stat().st_mtime for x in pasta.iterdir() if x.is_file()]
            if marcas:
                d_disco = datetime.fromtimestamp(min(marcas))
            else:
                d_disco = datetime.fromtimestamp(pasta.stat().st_mtime)
        except Exception:
            pass

    ref = d_banco or d_disco
    n = dias_desde(ref)
    guia = [t for t in tipos if "GUIA" in t.upper()]
    comp = [t for t in tipos if "COMPROVANTE" in t.upper()]

    linhas.append({
        "remessa": r["numero_remessa"],
        "status": r.get("status") or "",
        "cliente": (r.get("cliente") or "")[:40],
        "valor_guia": r.get("valor_guia"),
        "situacao": situacao,
        "pasta": str(pasta) if pasta else "",
        "n_pdf": len(pdfs),
        "pdfs": ", ".join(pdfs[:5]),
        "tipos": ", ".join(sorted(set(tipos)))[:70],
        "tem_guia": "SIM" if guia else "nao",
        "tem_comprovante": "SIM" if comp else "nao",
        "data_banco": r.get(COL_DATA) if COL_DATA else "",
        "data_disco": d_disco.date().isoformat() if d_disco else "",
        "dias": n if n is not None else "",
        "faixa": faixa(n),
    })

# ordena: maior tempo parado primeiro
linhas.sort(key=lambda x: (x["dias"] if x["dias"] != "" else -1),
            reverse=True)

print()
print("  %-16s %-14s %-24s %-6s %-5s %-5s %s"
      % ("remessa", "status", "situacao", "dias", "guia", "comp", "faixa"))
for l in linhas:
    print("  %-16s %-14s %-24s %-6s %-5s %-5s %s"
          % (l["remessa"], l["status"][:14], l["situacao"][:24],
             l["dias"], l["tem_guia"], l["tem_comprovante"], l["faixa"]))

print()
print("=" * 78)
print("DISTRIBUICAO POR FAIXA")
print("=" * 78)
faixas = Counter(l["faixa"] for l in linhas)
ordem = ["0-7 dias", "8-30 dias", "31-60 dias", "61-90 dias",
         "mais de 90 dias", "sem data"]
for f in ordem:
    if faixas.get(f):
        print("  %-18s %3d" % (f, faixas[f]))

print()
print("=" * 78)
print("O QUE OLHAR")
print("=" * 78)
com_guia = [l for l in linhas if l["tem_guia"] == "SIM"]
sem_nada = [l for l in linhas if l["situacao"] == "PASTA NAO LOCALIZADA"]
vazias = [l for l in linhas if l["situacao"] in ("PASTA VAZIA", "SO IMAGEM (sem PDF)")]

print("  pasta tem guia que o banco nao vinculou : %d" % len(com_guia))
if com_guia:
    print("     -> falha de IMPORTACAO. Ha documento, o vinculo se perdeu.")
    for l in com_guia[:8]:
        print("        %s  %s" % (l["remessa"], l["pdfs"][:50]))
print("  pasta nao localizada no disco           : %d" % len(sem_nada))
print("  pasta vazia ou so com imagem            : %d" % len(vazias))

antigas = [l for l in linhas if isinstance(l["dias"], int) and l["dias"] > 60]
print("  paradas ha mais de 60 dias              : %d" % len(antigas))
if antigas:
    print("     -> se a maioria estiver aqui, o problema nao e leitura.")
    print("        Sao remessas chegando sem o conjunto documental.")

if GRAVAR:
    destino = Path("_aging_sem_documento.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    print()
    print("  csv: %s" % destino.resolve())

print()
print("fim. nada foi alterado.")
