"""Relatorio completo dos comprovantes compartilhados.

Corrige dois defeitos dos scripts anteriores:
- grupo ja distribuido e comparado com a SOMA das guias, nao com o
  maior valor individual;
- todos os vereditos vao para o CSV, inclusive DIVERGENTE.

Para grupo com valor repetido e guias menores que o documento, procura
entre as remessas do mesmo CNPJ a combinacao que fecha o que falta.

Uso:
    python resumo_grupos.py
"""
import csv
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02
CSV_SAIDA = Path("_grupos_todos.csv")
STATUS_CANDIDATOS = (
    "AGUARDANDO_REEMBOLSO", "INCOMPLETA",
    "DIVERGENCIA_VALOR", "DIVERGENCIA_DATA", "DIVERGENCIA_NF",
    "REVISAO_MANUAL",
)


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def guia(reg):
    for k in ("valor_reembolso_esperado", "valor_pago_jadlog", "valor_guia"):
        v = num(reg.get(k))
        if v is not None:
            return v
    return None


def combinacao(itens, alvo):
    alvo_c = int(round(alvo * 100))
    tol_c = int(round(TOL * 100))
    teto = alvo_c + tol_c
    if alvo_c <= 0:
        return None
    prep = [(i, int(round(v * 100))) for i, (_, v) in enumerate(itens)
            if 0 < int(round(v * 100)) <= teto]
    dp = {0: ()}
    for idx, val in prep:
        for soma, combo in list(dp.items()):
            nova = soma + val
            if nova > teto or nova in dp:
                continue
            dp[nova] = combo + (idx,)
    for soma in range(max(0, alvo_c - tol_c), teto + 1):
        combo = dp.get(soma)
        if combo:
            return [itens[i] for i in combo]
    return None


registros = db.listar()
grupos = defaultdict(list)
for reg in registros:
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue
    arq = resolver(caminho, reg.get("numero_remessa"))
    if arq is None:
        continue
    try:
        h = hashlib.sha256(arq.read_bytes()).hexdigest()
    except OSError:
        continue
    grupos[h].append((reg.get("numero_remessa"), reg, arq))

compartilhados = {h: v for h, v in grupos.items() if len(v) > 1}
print("grupos compartilhados:", len(compartilhados))
print()

linhas = []
for h, itens in sorted(compartilhados.items(), key=lambda x: -len(x[1])):
    arquivo = itens[0][2].name
    n = len(itens)
    valores = [num(r.get("valor_reembolso_cliente")) for _, r, _ in itens]
    distintos = {v for v in valores if v is not None}
    soma_banco = round(sum(v for v in valores if v is not None), 2)
    guias = [guia(r) for _, r, _ in itens]
    soma_guias = round(sum(g for g in guias if g is not None), 2)
    cnpjs = {r.get("cnpj_cliente") for _, r, _ in itens if r.get("cnpj_cliente")}

    if not distintos:
        veredito, detalhe = "SEM_VALOR", ""
    elif len(distintos) > 1:
        if abs(soma_banco - soma_guias) <= TOL:
            veredito, detalhe = "DISTRIBUIDO_OK", "soma banco == soma guias"
        else:
            veredito = "DISTRIBUIDO_ESTRANHO"
            detalhe = "dif %.2f" % abs(soma_banco - soma_guias)
    else:
        doc = next(iter(distintos))
        if soma_guias > doc + TOL:
            veredito = "DIVERGENTE"
            detalhe = "guias %.2f > doc %.2f" % (soma_guias, doc)
        elif abs(doc - soma_guias) <= TOL:
            veredito = "INFLADO_COMPLETO"
            detalhe = "excesso %.2f" % (soma_banco - doc)
        else:
            veredito = "INCOMPLETO"
            falta = round(doc - soma_guias, 2)
            detalhe = "falta %.2f" % falta

    print("=" * 78)
    print("%s | %d remessas" % (arquivo[:56], n))
    print("  banco %.2f | guias %.2f | veredito %s (%s)"
          % (soma_banco, soma_guias, veredito, detalhe))

    if veredito == "INCOMPLETO" and len(cnpjs) == 1:
        cnpj = next(iter(cnpjs))
        doc = next(iter(distintos))
        falta = round(doc - soma_guias, 2)
        ja = {rem for rem, _, _ in itens}
        cand = []
        for reg in registros:
            rem = reg.get("numero_remessa")
            if rem in ja or reg.get("cnpj_cliente") != cnpj:
                continue
            if reg.get("status") not in STATUS_CANDIDATOS:
                continue
            g = guia(reg)
            if g is None or g > falta + TOL:
                continue
            cand.append((rem, g, reg.get("status")))
        print("  candidatos no mesmo CNPJ: %d" % len(cand))
        achado = combinacao([(r, g) for r, g, _ in cand], falta) if cand else None
        if achado:
            print("  ENCAIXOU:")
            total = 0.0
            for rem, g in achado:
                st = next(s for r, gg, s in cand if r == rem)
                total += g
                print("     %-18s %9.2f  [%s]" % (rem, g, st))
            print("     soma %.2f | falta %.2f" % (total, falta))
            detalhe += " | encaixou %d remessa(s)" % len(achado)
        else:
            print("  nenhuma combinacao fecha os %.2f" % falta)

    for rem, reg, _ in itens:
        linhas.append([
            rem, arquivo, n, reg.get("status"),
            reg.get("valor_reembolso_cliente"), guia(reg), veredito, detalhe,
        ])
    print()

with CSV_SAIDA.open("w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["remessa", "arquivo", "tamanho_grupo", "status",
                "valor_banco", "valor_guia", "veredito", "detalhe"])
    w.writerows(linhas)
print("planilha:", CSV_SAIDA, "|", len(linhas), "linhas")
