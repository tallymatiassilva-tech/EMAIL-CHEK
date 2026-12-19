"""Fecha o diagnostico dos comprovantes compartilhados.

Para cada comprovante em 2+ remessas, calcula a diferenca entre o valor
do documento e a soma das guias ja vinculadas, e procura entre as
remessas do mesmo CNPJ uma combinacao de guias que feche essa diferenca.

Vereditos:
  DISTRIBUIDO_OK      - ja reparado; valores distintos e soma igual ao doc
  INFLADO_COMPLETO    - valor repetido e guias fecham o doc; reparo seguro
  INCOMPLETO          - valor repetido e guias menores; faltam remessas
  DIVERGENTE          - guias somam MAIS que o doc; conferir
  SEM CNPJ            - grupo sem cnpj_cliente unico

Uso:
    python fechar_grupos.py
    python fechar_grupos.py --csv _grupos_final.csv

Somente leitura.
"""
import argparse
import csv
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02
TETO_MAX = 5_000_000  # centavos: 50 mil reais de teto para a busca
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


def valor_guia(reg):
    for chave in ("valor_reembolso_esperado", "valor_pago_jadlog", "valor_guia"):
        v = num(reg.get(chave))
        if v is not None:
            return v
    return None


def combinacao(itens, alvo, tol=TOL):
    """Subconjunto cuja soma fecha o alvo. DP sobre centavos."""
    alvo_cent = int(round(alvo * 100))
    tol_cent = int(round(tol * 100))
    teto = alvo_cent + tol_cent
    if alvo_cent <= 0 or teto > TETO_MAX:
        return None

    preparados = []
    for i, (rem, val) in enumerate(itens):
        c = int(round(val * 100))
        if 0 < c <= teto:
            preparados.append((i, c))

    dp = {0: ()}
    for idx, valor in preparados:
        for soma, combo in list(dp.items()):
            nova = soma + valor
            if nova > teto or nova in dp:
                continue
            dp[nova] = combo + (idx,)

    for soma in range(max(0, alvo_cent - tol_cent), teto + 1):
        combo = dp.get(soma)
        if combo:
            return [itens[i] for i in combo]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", dest="csv_saida")
    a = ap.parse_args()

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
    print("comprovantes distintos   :", len(grupos))
    print("compartilhados por 2+    :", len(compartilhados))
    print()

    contagem = Counter()
    inflacao = 0.0
    linhas = []

    for h, itens in sorted(compartilhados.items(), key=lambda x: -len(x[1])):
        valores = [num(r.get("valor_reembolso_cliente")) for _, r, _ in itens]
        distintos = {v for v in valores if v is not None}
        soma_banco = round(sum(v for v in valores if v is not None), 2)
        guias = [valor_guia(r) for _, r, _ in itens]
        soma_guias = round(sum(g for g in guias if g is not None), 2)
        cnpjs = {r.get("cnpj_cliente") for _, r, _ in itens if r.get("cnpj_cliente")}

        arquivo = itens[0][2].name
        print("=" * 80)
        print("%s | %d remessas" % (arquivo[:56], len(itens)))
        print("  soma no banco : %.2f" % soma_banco)
        print("  soma das guias: %.2f" % soma_guias)

        if not distintos:
            veredito = "SEM VALOR"
            contagem[veredito] += 1
            print("  VEREDITO      :", veredito)
            print()
            continue

        if len(distintos) > 1:
            doc = max(distintos)
            if abs(soma_banco - doc) <= TOL:
                veredito = "DISTRIBUIDO_OK"
            else:
                veredito = "DISTRIBUIDO_ESTRANHO"
            contagem[veredito] += 1
            print("  valores distintos: %d | maior %.2f" % (len(distintos), doc))
            print("  VEREDITO      :", veredito)
            print()
            continue

        doc = distintos.pop()
        print("  documento     : %.2f (repetido em todas)" % doc)
        falta = round(doc - soma_guias, 2)
        print("  falta cobrir  : %.2f" % falta)

        if soma_guias > doc + TOL:
            veredito = "DIVERGENTE"
            contagem[veredito] += 1
            print("  VEREDITO      :", veredito, "- guias somam mais que o documento")
            print()
            continue

        if falta <= TOL:
            veredito = "INFLADO_COMPLETO"
            contagem[veredito] += 1
            excesso = round(soma_banco - doc, 2)
            inflacao += excesso
            print("  VEREDITO      :", veredito, "- reparo seguro, excesso %.2f" % excesso)
            for rem, reg, _ in itens:
                linhas.append([rem, arquivo, len(itens), reg.get("status"),
                               reg.get("valor_reembolso_cliente"),
                               valor_guia(reg), veredito])
            print()
            continue

        # INCOMPLETO: procura as remessas que faltam
        veredito = "INCOMPLETO"
        contagem[veredito] += 1
        excesso = round(soma_banco - doc, 2)
        inflacao += excesso
        print("  VEREDITO      :", veredito, "- procurando remessas que faltam")

        if not cnpjs:
            print("  sem cnpj_cliente no grupo: busca impossivel")
            print()
            continue
        if len(cnpjs) > 1:
            print("  cnpj_cliente diferentes no grupo:", cnpjs, "- busca impossivel")
            print()
            continue

        cnpj = next(iter(cnpjs))
        ja_no_grupo = {rem for rem, _, _ in itens}
        candidatos = []
        for reg in registros:
            rem = reg.get("numero_remessa")
            if rem in ja_no_grupo:
                continue
            if reg.get("cnpj_cliente") != cnpj:
                continue
            if reg.get("status") not in STATUS_CANDIDATOS:
                continue
            g = valor_guia(reg)
            if g is None or g > falta + TOL:
                continue
            candidatos.append((rem, g, reg.get("status")))

        print("  cnpj_cliente  :", cnpj)
        print("  candidatos    :", len(candidatos))

        if not candidatos:
            print("  nenhuma remessa do mesmo CNPJ cabe no valor restante")
            print()
            continue

        itens_busca = [(rem, g) for rem, g, _ in candidatos]
        achado = combinacao(itens_busca, falta)

        if achado:
            print()
            print("  ENCAIXOU: essas remessas fecham os %.2f restantes" % falta)
            soma_ok = 0.0
            for rem, g in achado:
                st = next(s for r, gg, s in candidatos if r == rem)
                soma_ok += g
                print("     %-18s guia %9.2f  [%s]" % (rem, g, st))
            print("     soma %9.2f | documento %.2f | diferenca %.2f"
                  % (soma_ok, doc, abs(doc - (soma_guias + soma_ok))))
        else:
            print()
            print("  NENHUMA combinacao fecha os %.2f restantes." % falta)
            print("  maiores candidatos:")
            for rem, g, st in sorted(candidatos, key=lambda x: -x[1])[:8]:
                print("     %-18s guia %9.2f  [%s]" % (rem, g, st))

        for rem, reg, _ in itens:
            linhas.append([rem, arquivo, len(itens), reg.get("status"),
                           reg.get("valor_reembolso_cliente"),
                           valor_guia(reg), veredito])
        print()

    print("=" * 80)
    print("RESUMO")
    print("=" * 80)
    for v, n in contagem.most_common():
        print("  %-22s %d" % (v + ":", n))
    print()
    print("  duplicacao nos grupos com valor repetido: %.2f" % inflacao)
    print("  (valor gravado a mais no banco; nao e dinheiro, e registro)")

    if a.csv_saida and linhas:
        with open(a.csv_saida, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["remessa", "arquivo", "tamanho_grupo",
                        "status", "valor_banco", "valor_guia", "veredito"])
            w.writerows(linhas)
        print()
        print("planilha:", a.csv_saida)


if __name__ == "__main__":
    main()

