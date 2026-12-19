"""Lista de conferencia das 11 + integridade do lote 1. Somente leitura.

O QUE FAZ
    1. Lista as remessas com pago != guia: valores do banco, qual
       comprovante foi lido e todos os PDFs DISTINTOS da pasta.
    2. Escreve conferencia_manual.csv (abre no Excel com ; como separador).
    3. Confere o lote 1: soma, quantidade, duplicatas, remessas ausentes
       e se o total ainda bate com o comprovante de 760,02.

DEDUPLICACAO
    Os PDFs sao agrupados por hash de conteudo. Foi o que faltou na
    verificacao anterior, que contava ['25.73','25.73'] como dois
    comprovantes quando era o mesmo arquivo copiado.

SEM DECISAO AUTOMATICA
    A coluna "pista" e hipotese para orientar a leitura, nao veredito.
    Nada muda no banco, nenhum status e alterado.
"""
import csv
import hashlib
import logging
import re
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
for _n in ("ocr", "classifier", "pdf_reader", "pipeline", "database", "excel"):
    logging.getLogger(_n).setLevel(logging.ERROR)
logging.getLogger().setLevel(logging.ERROR)

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc
from document_classifier import classificar

TOL = 0.02
LOTE = 1
VALOR_COMPROVANTE = 760.02
CSV_SAIDA = Path("conferencia_manual.csv")


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return ""


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def docs_da_pasta(pasta):
    """PDFs distintos por hash, com tipo e valores lidos."""
    vistos = {}
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            h = hashlib.sha256(arq.read_bytes()).hexdigest()
        except OSError:
            continue
        if h in vistos:
            vistos[h]["copias"] += 1
            continue
        item = {"nome": arq.name, "copias": 1, "tipo": "?",
                "valor": None, "cnpj": None, "nosso": None}
        try:
            tipo, _ = classificar(arq)
            item["tipo"] = tipo
            if tipo == TipoDoc.GUIA:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA)
                item["valor"] = d.get("valor_guia")
                item["cnpj"] = d.get("cnpj")
                item["nosso"] = d.get("numero_guia")
            elif tipo == TipoDoc.COMP_JADLOG:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_JADLOG)
                item["valor"] = d.get("valor_pago_jadlog")
                item["nosso"] = d.get("nosso_numero")
            elif tipo == TipoDoc.COMP_CLIENTE:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_CLIENTE)
                item["valor"] = d.get("valor_reembolso")
        except Exception:
            pass
        vistos[h] = item
    return list(vistos.values())


def pista(reg, docs):
    """Hipotese para orientar a leitura. Nao decide nada."""
    vg = reg.get("valor_guia")
    ng = dig(reg.get("numero_guia"))
    comps = [d for d in docs if d["tipo"] == TipoDoc.COMP_JADLOG
             and d["valor"]]
    if not comps:
        return "sem comprovante Jadlog legivel na pasta"
    dicas = []
    if len(comps) > 1:
        dicas.append("%d comprovantes distintos - identificar qual e o da "
                     "remessa" % len(comps))
    if ng:
        casam = [c for c in comps if dig(c["nosso"]) == ng]
        if casam:
            dicas.append("nosso_numero confere com a guia")
        else:
            dicas.append("nosso_numero NAO confere com a guia")
    if vg and len(comps) == 1:
        if abs(float(comps[0]["valor"]) - float(vg)) <= TOL:
            dicas.append("unico comprovante, valor igual a guia")
        else:
            dicas.append("unico comprovante, valor diferente da guia")
    return " | ".join(dicas) or "sem elementos para hipotese"


# ---------------------------------------------------------------- 1 e 2
with db.cursor() as cur:
    cur.execute(
        "SELECT * FROM reembolsos "
        "WHERE valor_pago_jadlog IS NOT NULL AND valor_guia IS NOT NULL "
        "AND ABS(valor_pago_jadlog - valor_guia) > ? "
        "ORDER BY numero_remessa", (TOL,))
    alvos = [dict(r) for r in cur.fetchall()]

print("=" * 78)
print("1. CONFERENCIA MANUAL: %d REMESSAS COM PAGO != GUIA" % len(alvos))
print("=" * 78)

linhas_csv = []
for reg in alvos:
    rem = reg["numero_remessa"]
    pasta = Path(PASTA_ANEXOS_PADRAO) / rem
    print()
    print("-" * 78)
    print("  %s  %s" % (rem, (reg.get("cliente") or "")[:40]))
    print("     status          : %s" % reg.get("status"))
    print("     cnpj            : %s" % (dig(reg.get("cnpj_guia")
                                          or reg.get("cnpj_cliente")) or "-"))
    print("     valor_guia      : %s" % f(reg.get("valor_guia")))
    print("     valor_pago      : %s" % f(reg.get("valor_pago_jadlog")))
    print("     numero_guia     : %s" % (reg.get("numero_guia") or "-"))
    print("     nosso_num_jadlog: %s" % (reg.get("nosso_numero_jadlog") or "-"))
    print("     comp. lido      : %s"
          % (Path(reg.get("caminho_comp_jadlog") or "").name or "-"))

    if not pasta.is_dir():
        print("     PASTA AUSENTE")
        linhas_csv.append([rem, reg.get("cliente"), reg.get("status"),
                           f(reg.get("valor_guia")), f(reg.get("valor_pago_jadlog")),
                           "", 0, 0, "", "pasta ausente"])
        continue

    docs = docs_da_pasta(pasta)
    comps = [d for d in docs if d["tipo"] == TipoDoc.COMP_JADLOG and d["valor"]]
    print("     %d PDF(s) distinto(s):" % len(docs))
    for d in docs:
        print("        %-40s %-22s %9s%s"
              % (d["nome"][:40], d["tipo"], f(d["valor"]),
                 "  (x%d)" % d["copias"] if d["copias"] > 1 else ""))

    dica = pista(reg, docs)
    print("     pista           : %s" % dica)

    linhas_csv.append([
        rem,
        reg.get("cliente") or "",
        reg.get("status") or "",
        f(reg.get("valor_guia")),
        f(reg.get("valor_pago_jadlog")),
        f(round(float(reg.get("valor_pago_jadlog") or 0)
                - float(reg.get("valor_guia") or 0), 2)),
        reg.get("numero_guia") or "",
        reg.get("nosso_numero_jadlog") or "",
        Path(reg.get("caminho_comp_jadlog") or "").name,
        len(docs),
        len(comps),
        " / ".join(f(c["valor"]) for c in comps),
        dica,
    ])

cabecalho = ["remessa", "cliente", "status", "valor_guia", "valor_pago",
             "diferenca", "numero_guia", "nosso_numero_jadlog",
             "comprovante_lido", "pdfs_distintos", "comprovantes_jadlog",
             "valores_comprovantes", "pista"]
with CSV_SAIDA.open("w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(cabecalho)
    w.writerows(linhas_csv)
print()
print("CSV gerado: %s (%d linha(s))" % (CSV_SAIDA, len(linhas_csv)))

# ---------------------------------------------------------------- 3
print()
print("=" * 78)
print("3. INTEGRIDADE DO LOTE %d" % LOTE)
print("=" * 78)

with db.cursor() as cur:
    cur.execute("SELECT * FROM lotes WHERE id = ?", (LOTE,))
    linha = cur.fetchone()
    if not linha:
        print("  lote %d nao existe" % LOTE)
        raise SystemExit(0)
    lote = dict(linha)
    cur.execute("SELECT * FROM lote_remessas WHERE lote_id = ?", (LOTE,))
    vinc = [dict(r) for r in cur.fetchall()]
    cur.execute("PRAGMA table_info(lotes)")
    cols_lote = {r["name"] for r in cur.fetchall()}

soma = round(sum(v.get("valor_declarado") or 0 for v in vinc), 2)

print("  arquivo                :", lote.get("arquivo"))
print("  qtd_remessas gravada   :", lote.get("qtd_remessas"))
print("  linhas em lote_remessas:", len(vinc))
print("  soma valor_declarado   : %.2f" % soma)
print("  valor_declarado gravado: %.2f" % (lote.get("valor_declarado") or 0))
print("  comprovante_valor      : %.2f" % (lote.get("comprovante_valor") or 0))
if "valor_sobra" in cols_lote:
    print("  valor_sobra            : %s" % lote.get("valor_sobra"))
print("  comprovante_caminho    : %s"
      % (Path(lote.get("comprovante_caminho") or "").name or "-"))

contagem = {}
for v in vinc:
    contagem[v["numero_remessa"]] = contagem.get(v["numero_remessa"], 0) + 1
repetidas = {k: n for k, n in contagem.items() if n > 1}

faltando, status, vg, vp = [], {}, 0.0, 0.0
with db.cursor() as cur:
    for v in vinc:
        cur.execute("SELECT status, valor_guia, valor_pago_jadlog "
                    "FROM reembolsos WHERE numero_remessa = ?",
                    (v["numero_remessa"],))
        r = cur.fetchone()
        if not r:
            faltando.append(v["numero_remessa"])
            continue
        status[r["status"]] = status.get(r["status"], 0) + 1
        vg += float(r["valor_guia"] or 0)
        vp += float(r["valor_pago_jadlog"] or 0)

print("  remessas repetidas     :", repetidas or "nenhuma")
print("  remessas ausentes      :", faltando or "nenhuma")
print("  soma valor_guia        : %.2f" % round(vg, 2))
print("  soma valor_pago_jadlog : %.2f" % round(vp, 2))
print("  status das remessas do lote:")
for k, n in sorted(status.items(), key=lambda kv: -kv[1]):
    print("     %-28s %2d" % (k, n))

checks = [
    ("qtd_remessas bate com as linhas",
     lote.get("qtd_remessas") == len(vinc)),
    ("valor_declarado bate com a soma",
     abs(soma - float(lote.get("valor_declarado") or 0)) <= TOL),
    ("soma bate o comprovante 760,02",
     abs(soma - VALOR_COMPROVANTE) <= TOL),
    ("nenhuma remessa repetida", not repetidas),
    ("todas as remessas existem no banco", not faltando),
]
print()
for nome, ok in checks:
    print("  [%s] %s" % ("OK" if ok else "!!", nome))
print()
if all(ok for _, ok in checks):
    print("  LOTE INTEGRO")
else:
    print("  LOTE COM PENDENCIA: veja os itens marcados com !!")
