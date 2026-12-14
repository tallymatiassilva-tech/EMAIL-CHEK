"""Aging real das remessas sem documento. Leitura apenas.

POR QUE ESTE SCRIPT EXISTE
    O relatorio anterior mediu errado em dois pontos:
      1. filtrava .pdf e chamava de "sem documento" a remessa que tem
         imagem vinculada e existente
      2. usava data_importacao, que esta em 2026-12-11 nas 989 remessas
         (sobrescrita em massa), entao "dias" nao media espera

    Este script mede por EXISTENCIA DE ARQUIVO, aceitando qualquer
    extensao, e data por mtime do sistema de arquivos, que nao depende
    do banco.

O QUE RESPONDE
    1. o patch da fatura funciona nos tres invoices reais
    2. das 989, quantas realmente nao tem arquivo nenhum
    3. entre essas, quais sao RECUPERAVEIS (pasta tem arquivos que o
       banco nao vinculou) e quais nao tem nada mesmo
    4. ha quanto tempo cada uma esta parada, pelo disco

USO
    python aging_real.py
    python aging_real.py --csv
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
IGNORAR = {"__pycache__", ".git", "exportacoes", "_backups", "backups",
           "_lixeira", "_quarentena", ".venv", "venv",
           "site-packages", "Tesseract-OCR"}


def norm(v):
    return (v or "").strip()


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


# ------------------------------------------------------------ 1. patch
print("=" * 78)
print("1. PATCH DA FATURA NOS INVOICES REAIS")
print("=" * 78)

mod = importlib.import_module("document_classifier")
fn = mod.classificar
texto_mod = Path("document_classifier.py").read_text(
    encoding="utf-8-sig", errors="ignore")
print("  marcador no arquivo : %s"
      % ("presente" if "# === PATCH FATURA (adapta) ===" in texto_mod
         else "AUSENTE"))

with db.cursor() as c:
    c.execute("SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
              "caminho_comp_cliente FROM reembolsos "
              "WHERE numero_remessa IN (?,?,?)",
              ("18226901055723", "18226901141285", "18226901149915"))
    faturas_regs = [dict(r) for r in c.fetchall()]

pasta_fatura = {}
for r in faturas_regs:
    for col in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        p = Path(norm(r.get(col)))
        if p.is_file():
            pasta_fatura[r["numero_remessa"]] = p.parent
            break

achados_patch = 0
for rem, pasta in pasta_fatura.items():
    alvos = [x for x in pasta.iterdir()
             if x.is_file() and re.search(r"invoice|fatura", x.name, re.I)]
    for x in alvos[:2]:
        res = fn(x)
        tipo = str(res[0] if isinstance(res, tuple) else res)
        ok = "DESCONHECID" in tipo.upper()
        achados_patch += 1 if ok else 0
        print("  %-14s %-42s -> %-24s %s"
              % (rem, x.name[:42], tipo[:24], "OK" if ok else "AINDA COMPROVANTE"))

if not pasta_fatura:
    print("  nenhuma pasta localizada pelas tres remessas (esperado: vínculos vazios)")

# ------------------------------------------------------------ 2. universo
with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    nomes = [dict(r)["name"] for r in c.fetchall()]
    c.execute("SELECT numero_remessa, status, cliente, valor_guia, "
              "data_vencimento, caminho_guia, caminho_comp_jadlog, "
              "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa")
    regs = [dict(r) for r in c.fetchall()]

todos_caminhos = [norm(r.get(c)) for r in regs
                  for c in ("caminho_guia", "caminho_comp_jadlog",
                            "caminho_comp_cliente")]
todos_caminhos = [x for x in todos_caminhos if x]

raiz = Path(".")
if todos_caminhos:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(x)
                                        for x in todos_caminhos]))
        if raiz.is_file() or raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        pass

print()
print("=" * 78)
print("2. UNIVERSO POR EXISTENCIA DE ARQUIVO (qualquer extensao)")
print("=" * 78)
print("  raiz : %s" % raiz)

cont = Counter()
sem_nada = []

for r in regs:
    existentes = []
    nulos = 0
    for col in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        v = norm(r.get(col))
        if not v:
            nulos += 1
            continue
        p = Path(v)
        if p.is_file():
            existentes.append((col, p))

    if existentes:
        exts = {p.suffix.lower() for _, p in existentes}
        if exts <= {".pdf"}:
            cont["SÓ PDF"] += 1
        elif ".pdf" in exts:
            cont["PDF + IMAGEM"] += 1
        else:
            cont["SÓ IMAGEM"] += 1
        continue

    cont["NENHUM ARQUIVO EXISTE"] += 1
    sem_nada.append((r, nulos))

for k, v in cont.most_common():
    print("  %-28s %4d" % (k, v))
print("  %-28s %4d" % ("TOTAL", sum(cont.values())))
print()
print("  remessas sem nenhum arquivo existente: %d" % len(sem_nada))

# ------------------------------------------------------------ 3. detalhe
print()
print("=" * 78)
print("3. AS %d SEM NENHUM ARQUIVO" % len(sem_nada))
print("=" * 78)

linhas = []
situacao_cont = Counter()

for r, nulos in sem_nada:
    pasta = None
    for col in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        v = norm(r.get(col))
        if v:
            cand = Path(v).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        cand = raiz / r["numero_remessa"]
        if cand.is_dir():
            pasta = cand

    if pasta is None:
        situacao = "PASTA NAO LOCALIZADA"
        arquivos = []
        mtime = None
    else:
        arquivos = [x for x in pasta.iterdir()
                    if x.is_file() and not x.name.startswith(".")]
        try:
            marcas = [x.stat().st_mtime for x in arquivos]
            mtime = datetime.fromtimestamp(
                min(marcas) if marcas else pasta.stat().st_mtime)
        except Exception:
            mtime = None
        if not arquivos:
            situacao = "PASTA VAZIA"
        else:
            situacao = "PASTA TEM ARQUIVO, BANCO NAO VINCULOU"
    situacao_cont[situacao] += 1

    dias = (datetime.now() - mtime).days if mtime else None

    linhas.append({
        "remessa": r["numero_remessa"],
        "status": r.get("status") or "",
        "cliente": (r.get("cliente") or "")[:40],
        "valor_guia": r.get("valor_guia"),
        "vencimento": (r.get("data_vencimento") or "")[:10],
        "caminhos_vazios": nulos,
        "situacao": situacao,
        "pasta": str(pasta) if pasta else "",
        "n_arquivos": len(arquivos),
        "arquivos": ", ".join(x.name for x in arquivos[:5])[:120],
        "modificado": mtime.date().isoformat() if mtime else "",
        "dias": dias if dias is not None else "",
        "faixa": faixa(dias),
    })

linhas.sort(key=lambda x: (x["dias"] if x["dias"] != "" else -1), reverse=True)

print()
print("  %-16s %-14s %-38s %-11s %-6s %s"
      % ("remessa", "status", "situacao", "modificado", "dias", "arquivos"))
for l in linhas:
    print("  %-16s %-14s %-38s %-11s %-6s %s"
          % (l["remessa"], l["status"][:14], l["situacao"][:38],
             l["modificado"] or "-", l["dias"], l["n_arquivos"]))

print()
print("=" * 78)
print("POR SITUACAO")
print("=" * 78)
for k, v in situacao_cont.most_common():
    print("  %-40s %3d" % (k, v))

print()
print("=" * 78)
print("POR FAIXA (mtime do disco)")
print("=" * 78)
fx = Counter(l["faixa"] for l in linhas)
for f in ("0-7 dias", "8-30 dias", "31-60 dias", "61-90 dias",
          "mais de 90 dias", "sem data"):
    if fx.get(f):
        print("  %-18s %3d" % (f, fx[f]))

# ------------------------------------------------------------ 4. leitura
recuperaveis = [l for l in linhas
                if l["situacao"] == "PASTA TEM ARQUIVO, BANCO NAO VINCULOU"]
vazias = [l for l in linhas if l["situacao"] == "PASTA VAZIA"]
sumidas = [l for l in linhas if l["situacao"] == "PASTA NAO LOCALIZADA"]

print()
print("=" * 78)
print("LEITURA")
print("=" * 78)
print("  recuperaveis por reprocessamento : %d" % len(recuperaveis))
for l in recuperaveis[:10]:
    print("    %s  %s" % (l["remessa"], l["arquivos"][:70]))
print("  pasta vazia (nada chegou)        : %d" % len(vazias))
print("  pasta nao localizada no disco    : %d" % len(sumidas))
print()
print("  Recuperavel = ha arquivo na pasta e o banco nao vinculou.")
print("  Reprocessar a pasta resolve. O resto depende da origem.")

if GRAVAR and linhas:
    destino = Path("_aging_real.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    print()
    print("  csv: %s" % destino.resolve())

print()
print("fim. nada foi alterado.")
