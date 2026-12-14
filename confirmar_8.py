"""Gera a planilha de confirmacao dos 8 candidatos a comprovante do cliente.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.
Grava apenas _confirmar_8.csv na raiz do projeto.

O QUE ENTREGA
    Uma linha por arquivo candidato, pronta para abrir no Excel, com:
      remessa, cliente, valor_guia, valor_pago_jadlog
      arquivo, direcao apontada, marcador e distancia
      valores encontrados no texto
      se o valor do texto bate com a guia (sinal de pagamento de guia)
      o TRECHO que decidiu
      o texto completo

COMO CONFIRMAR EM 1 MINUTO
    Ordene pela coluna valor_bate_guia.
      SIM  -> o documento e pagamento da propria guia. Nao falta reembolso.
      NAO  -> valor diferente da guia. Confira o trecho: se a Jadlog
              aparece em 'dados do recebedor', e reembolso do cliente.

USO
    python confirmar_8.py
"""
import csv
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


def num(s):
    try:
        return float(s.replace(".", "").replace(",", "."))
    except (AttributeError, ValueError):
        return None


def auditar(t):
    baixo = t.lower()
    pos = baixo.find("jadlog")
    if pos < 0:
        return "sem_jadlog", "-", 0, "(sem a palavra jadlog)", 0
    ini = max(0, pos - 170)
    fim = min(len(t), pos + 130)
    trecho = t[ini:fim]
    antes = baixo[:pos]
    i_rec = max(((antes.rfind(k), k) for k in RECEBEU), default=(-1, "-"))
    i_pag = max(((antes.rfind(k), k) for k in PAGOU), default=(-1, "-"))
    if i_rec[0] > i_pag[0] and i_rec[0] >= 0:
        d = pos - i_rec[0]
        return ("JADLOG_RECEBEU" if d < 260 else "recebeu_distante",
                i_rec[1], d, trecho, pos)
    if i_pag[0] >= 0:
        d = pos - i_pag[0]
        return ("JADLOG_PAGOU" if d < 260 else "pagou_distante",
                i_pag[1], d, trecho, pos)
    return "indefinida", "-", 0, trecho, pos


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
vistos = set()
linhas = []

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

        rot, marc, dist, trecho, _ = auditar(t)
        vg = num(r.get("valor_guia"))
        vp = num(r.get("valor_pago_jadlog"))
        achados = [num(v) for v in VALOR.findall(t)]
        achados = [a for a in achados if a]
        bate_guia = ""
        if vg and achados:
            bate_guia = "SIM" if any(abs(a - vg) < 0.02 for a in achados) else "NAO"
        bate_pago = ""
        if vp and achados:
            bate_pago = "SIM" if any(abs(a - vp) < 0.02 for a in achados) else "NAO"

        linhas.append({
            "remessa": r["numero_remessa"],
            "cliente": (r.get("cliente") or "")[:60],
            "status": r.get("status") or "",
            "valor_guia": r.get("valor_guia"),
            "valor_pago_jadlog": r.get("valor_pago_jadlog"),
            "arquivo": x.name,
            "direcao": rot,
            "marcador": marc,
            "distancia": dist,
            "valores_no_texto": ", ".join("%.2f" % a for a in achados[:5]),
            "valor_bate_guia": bate_guia,
            "valor_bate_pago": bate_pago,
            "trecho": trecho,
            "texto": t,
        })

alvo = Path("_confirmar_8.csv")
campos = list(linhas[0].keys()) if linhas else []
with alvo.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=campos, delimiter=";")
    w.writeheader()
    w.writerows(linhas)

print("=" * 78)
print("CONFIRMACAO DOS CANDIDATOS")
print("=" * 78)
print("  arquivos : %d" % len(linhas))
print("  remessas : %d" % len({l["remessa"] for l in linhas}))
print("  csv      : %s" % alvo.resolve())
print()
print("  %-16s %-10s %-9s %-9s %s"
      % ("remessa", "direcao", "bate_guia", "bate_pago", "arquivo"))
for l in linhas:
    print("  %-16s %-10s %-9s %-9s %s"
          % (l["remessa"], l["direcao"][:10], l["valor_bate_guia"] or "-",
             l["valor_bate_pago"] or "-", l["arquivo"][:34]))

confirmados = [l for l in linhas
               if l["direcao"].startswith("JADLOG_RECEBEU")
               and l["valor_bate_guia"] == "NAO"]
rems = {l["remessa"] for l in confirmados}

print()
print("=" * 78)
print("LEITURA")
print("=" * 78)
print("  candidatos com Jadlog recebendo E valor diferente da guia:")
print("  %d arquivo(s) em %d remessa(s)" % (len(confirmados), len(rems)))
for rem in sorted(rems):
    print("    %s" % rem)
print()
print("  Esses sao os que parecem reembolso do cliente fora do banco.")
print("  Os demais sao pagamento da propria guia ou leitura duvidosa.")
print("  Abra o csv e confira a coluna trecho antes de qualquer mudanca.")

print()
print("fim. banco intocado.")
