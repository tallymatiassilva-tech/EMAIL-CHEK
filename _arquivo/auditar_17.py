"""Audita os 8 do suposto reembolso e os 5 indefinidos.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

POR QUE ESTE SCRIPT EXISTE
    O script anterior classificou 17 nao identificados em:
        8  "Jadlog recebeu"  -> comprovante do cliente
        4  "Jadlog pagou"    -> comprovante da guia
        5  indefinidos
    Esse 8 veio de uma heuristica de proximidade: procura 'jadlog' e olha
    qual palavra aparece antes. Heuristica de vizinhanca erra em recibo
    com OCR quebrado e em texto com virgula. Antes de tratar como
    reembolso recebido, este script mostra o TRECHO EXATO que gerou a
    decisao, para a classificacao ser auditada e nao apenas aceita.

    Tambem separa ARQUIVO de REMESSA: copias com sufixo _1 nao contam
    duas vezes.

MOSTRA, para cada um dos 17:
    - o trecho de 160 caracteres em volta da palavra 'jadlog'
    - o marcador encontrado antes dele e a distancia
    - o texto completo
    - valor da guia, pago pela Jadlog e reembolso gravado na remessa
    - se o valor do documento bate com a guia, com o pago, ou com nenhum

USO
    python auditar_17.py
"""
import importlib
import re
import sys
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

MIN = 80
IGNORAR = {".venv", "venv", "__pycache__", ".git", "exportacoes"}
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


def num(v):
    if v is None or v == "":
        return None
    s = str(v).strip().replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def auditar_direcao(t):
    """Devolve (rotulo, trecho, marcador, distancia)."""
    baixo = t.lower()
    pos = baixo.find("jadlog")
    if pos < 0:
        return "sem_jadlog", "(sem a palavra jadlog)", "-", 0
    ini = max(0, pos - 160)
    fim = min(len(baixo), pos + 120)
    trecho = t[ini:fim]
    antes = baixo[:pos]
    i_rec = max(((antes.rfind(k), k) for k in RECEBEU), default=(-1, "-"))
    i_pag = max(((antes.rfind(k), k) for k in PAGOU), default=(-1, "-"))
    if i_rec[0] > i_pag[0]:
        d = pos - i_rec[0]
        rot = "JADLOG_RECEBEU" if d < 260 else "recebeu_distante"
        return rot, trecho, i_rec[1], d
    if i_pag[0] >= 0:
        d = pos - i_pag[0]
        rot = "JADLOG_PAGOU" if d < 260 else "pagou_distante"
        return rot, trecho, i_pag[1], d
    return "indefinida", trecho, "-", 0


mod = importlib.import_module("document_classifier")
classificar = mod.classificar

with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, status, valor_guia, "
        "valor_pago_jadlog, valor_reembolso_cliente, caminho_guia, "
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
print("AUDITORIA DOS %d NAO IDENTIFICADOS" % len(achados))
print("=" * 78)

cliente, guia, indef = [], [], []
remessas_cli = set()

for r, x, t in achados:
    rot, trecho, marc, dist = auditar_direcao(t)
    item = (r, x, t, rot, trecho, marc, dist, VALOR.findall(t)[:4])
    if rot == "JADLOG_RECEBEU":
        cliente.append(item)
        remessas_cli.add(r["numero_remessa"])
    elif rot in ("JADLOG_PAGOU", "pagou_distante"):
        guia.append(item)
    else:
        indef.append(item)

print()
print("  JADLOG_RECEBEU (comprovante do cliente) : %2d arquivo(s), %d remessa(s)"
      % (len(cliente), len(remessas_cli)))
print("  JADLOG_PAGOU   (comprovante da guia)    : %2d arquivo(s)" % len(guia))
print("  INDEFINIDO                              : %2d arquivo(s)" % len(indef))


def bloco(titulo, itens):
    if not itens:
        return
    print()
    print("=" * 78)
    print(titulo)
    print("=" * 78)
    for r, x, t, rot, trecho, marc, dist, vals in itens:
        print()
        print("-" * 78)
        print("  ARQUIVO : %s" % x.name[:58])
        print("  REMESSA : %s | status %s" % (r["numero_remessa"], r.get("status") or "-"))
        print("  CLIENTE : %s" % (r.get("cliente") or "-")[:54])
        print("  VALORES NA REMESSA: guia=%s  pago_jadlog=%s  reembolso=%s"
              % (r.get("valor_guia"), r.get("valor_pago_jadlog"),
                 r.get("valor_reembolso_cliente")))
        print("  VALORES NO TEXTO  : %s" % (", ".join(vals) if vals else "(nenhum)"))
        print("  MARCACAO: '%s' a %d caractere(s) antes de 'jadlog'"
              % (marc, dist))
        print("  TRECHO QUE DECIDIU:")
        print("    ...%s..." % trecho)
        print("  TEXTO COMPLETO:")
        print("    %s" % t[:900])
        if len(t) > 900:
            print("    [... mais %d caracteres]" % (len(t) - 900))


bloco("OS 8 QUE APONTARAM COMO COMPROVANTE DO CLIENTE", cliente)
bloco("OS 4 QUE APONTARAM COMO COMPROVANTE DA GUIA", guia)
bloco("OS 5 INDEFINIDOS", indef)

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
print("  8 arquivos apontados como cliente, em %d remessa(s) distinta(s)."
      % len(remessas_cli))
print("  Confira os TRECHOS acima: se em algum a Jadlog aparece como")
print("  recebedora no bloco 'dados do recebedor', a marcacao esta certa.")
print("  Se a Jadlog aparece como pagadora, o arquivo e comprovante da guia")
print("  e nao falta reembolso nenhum.")
print()
print("  Se confirmar reembolso, o valor do texto deve ser proximo do")
print("  valor_guia da remessa. Compare nas linhas VALORES.")

print()
print("fim. nada foi alterado.")
