"""Os 17 nao identificados: texto, valor e direcao.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

CONTEXTO
    A varredura por arquivo fechou em:
        tipos distintos devolvidos : 3
        arquivos nao identificados : 17
        com texto legivel          : 17
    Nenhum comprovante do cliente ficou sem vinculo, mas estes 17 tem
    texto e o document_classifier nao nomeia o tipo. Um deles pode ser
    comprovante de reembolso que o classificador nao reconhece.

COMO LE A DIRECAO
    Procura 'jadlog' no texto e olha qual marcador aparece antes dele:
      recebedor / creditado / destinatario / favorecido
          -> Jadlog RECEBEU -> comprovante do cliente (reembolso)
      pagador / debitado / remetente
          -> Jadlog PAGOU   -> comprovante da guia
    Nao decide nada no banco: so separa o que precisa de olho humano.

USO
    python amostra_17.py            # imprime na tela
    python amostra_17.py --csv      # grava _residuo_17.csv
"""
import csv
import importlib
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

try:
    import pymupdf
except Exception:
    import fitz as pymupdf

CSV = "--csv" in sys.argv
IGNORAR = {".venv", "venv", "__pycache__", ".git", "exportacoes"}
MIN = 80

RECEBEU = ("recebedor", "creditado", "destinatario", "destinatário",
           "favorecido", "recebeu")
PAGOU = ("pagador", "debitado", "remetente", "pagou")
VALOR = re.compile(r"(\d{1,3}(?:\.\d{3})*,\d{2})")


def texto_pdf(p):
    try:
        with pymupdf.open(p) as d:
            return re.sub(r"\s+", " ",
                          "\n".join(pg.get_text() for pg in d)).strip()
    except Exception:
        return ""


def direcao(t):
    """Quem e a Jadlog: pagadora ou recebedora."""
    baixo = t.lower()
    pos = baixo.find("jadlog")
    if pos < 0:
        return "sem_jadlog"
    antes = baixo[:pos]
    i_rec = max((antes.rfind(k) for k in RECEBEU), default=-1)
    i_pag = max((antes.rfind(k) for k in PAGOU), default=-1)
    if i_rec > i_pag and pos - i_rec < 260:
        return "JADLOG_RECEBEU (comprovante do cliente)"
    if i_pag > i_rec and pos - i_pag < 260:
        return "JADLOG_PAGOU (comprovante da guia)"
    return "indefinida"


mod = importlib.import_module("document_classifier")
classificar = mod.classificar

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, valor_guia, caminho_guia, "
        "caminho_comp_jadlog, caminho_comp_cliente FROM reembolsos "
        "ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]


def p(r, col):
    return (r.get(col) or "").strip()


gravados = {Path(p(r, c)).name.lower() for r in regs
            for c in ("caminho_guia", "caminho_comp_jadlog",
                      "caminho_comp_cliente") if p(r, c)}

sem = [r for r in regs if not p(r, "caminho_comp_cliente")]

achados = []
vistos = set()

for r in sem:
    pasta = None
    for col in ("caminho_comp_jadlog", "caminho_guia"):
        if p(r, col):
            cand = Path(p(r, col)).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        continue
    for x in pasta.glob("*.pdf"):
        chave = str(x).lower()
        if chave in vistos or x.name.lower() in gravados:
            continue
        vistos.add(chave)
        try:
            res = classificar(x)
        except Exception:
            continue
        tipo = str(res[0] if isinstance(res, tuple) else res)
        if "DESCONHECIDO" not in tipo.upper():
            continue
        t = texto_pdf(x)
        if len(t) < MIN:
            continue
        achados.append((r, x, t))

print("=" * 78)
print("RESIDUO: %d ARQUIVO(S) COM TEXTO E SEM TIPO" % len(achados))
print("=" * 78)

cont = Counter()
for r, x, t in achados:
    d = direcao(t)
    cont[d] += 1

for d, n in cont.most_common():
    print("  %-44s %3d" % (d, n))

print()
for i, (r, x, t) in enumerate(achados, 1):
    d = direcao(t)
    vals = VALOR.findall(t)[:3]
    print("-" * 78)
    print("  %2d) %s" % (i, x.name[:56]))
    print("      remessa : %s | status %s" % (r["numero_remessa"], r.get("status") or "-"))
    print("      cliente : %s" % (r.get("cliente") or "-")[:52])
    print("      guia    : %s" % (r.get("valor_guia") or "-"))
    print("      direcao : %s" % d)
    print("      valores : %s" % (", ".join(vals) if vals else "(nenhum)"))
    print("      texto   : %s" % t[:300])

if CSV:
    destino = Path("_residuo_17.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["remessa", "cliente", "arquivo", "direcao", "texto"])
        for r, x, t in achados:
            w.writerow([r["numero_remessa"], r.get("cliente"),
                        x.name, direcao(t), t])
    print()
    print("  csv gravado: %s" % destino)

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
n_cli = cont.get("JADLOG_RECEBEU (comprovante do cliente)", 0)
n_pag = cont.get("JADLOG_PAGOU (comprovante da guia)", 0)
print("  Jadlog recebeu (comprovante do cliente) : %d" % n_cli)
print("  Jadlog pagou   (comprovante da guia)    : %d" % n_pag)
print("  indefinidos                             : %d"
      % (len(achados) - n_cli - n_pag))
if n_cli:
    print()
    print("  %d arquivo(s) parecem comprovante de reembolso que o" % n_cli)
    print("  classificador nao reconheceu. Esses sao reembolso recebido")
    print("  fora do banco e merecem regra de layout.")
else:
    print()
    print("  Nenhum dos 17 parece comprovante do cliente pela leitura do")
    print("  texto. Se confirmar, os 17 sao documentos de outro tipo.")

print()
print("fim. nada foi alterado.")
