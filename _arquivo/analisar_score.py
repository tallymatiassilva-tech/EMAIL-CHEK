"""Score: qual criterio derruba as cinco e quanto vale o corte atual.

1. Parametros de score do config (pesos e minimo).
2. Lados Jadlog e cliente de cada uma das cinco, com detalhe_score.
3. Simulacao de status sob cortes 80 / 85 / 90 / 95.
4. Distribuicao de score em todas as remessas em revisao.

Somente leitura: conciliar() nao grava nada.
"""
import config
import database as db
import conciliation_engine

ALVOS = [
    "18170500879259", "18170500879431", "18170500879427",
    "18170500879144", "18170500877761",
]
CORTES = (80, 85, 90, 95)


def num(v, casas=2):
    try:
        return ("%." + str(casas) + "f") % float(v)
    except (TypeError, ValueError):
        return str(v)


print("=" * 78)
print("1. PARAMETROS DE SCORE NO CONFIG")
print("=" * 78)
achou = False
for nome in sorted(dir(config)):
    if nome.startswith("_"):
        continue
    if not any(t in nome.upper() for t in
               ("SCORE", "PESO", "PONTOS", "MINIMO", "LIMIAR", "CORTE")):
        continue
    print("  %-26s %r" % (nome, getattr(config, nome)))
    achou = True
if not achou:
    print("  nenhum nome com SCORE/PESO/MINIMO no config")

print()
print("  dicionarios numericos (possiveis pesos):")
for nome in sorted(dir(config)):
    valor = getattr(config, nome)
    if isinstance(valor, dict) and valor and all(
        isinstance(v, (int, float)) for v in valor.values()
    ):
        print("    %-24s %s" % (nome, valor))

print()
print("=" * 78)
print("2. O QUE CADA LADO DECIDE")
print("=" * 78)

resultados = {}
for remessa in ALVOS:
    reg = db.buscar_por_remessa(remessa) or {}
    print()
    print("-" * 78)
    print(remessa, "| banco:", reg.get("status"),
          "| score gravado:", reg.get("score"))
    print("-" * 78)
    try:
        r = conciliation_engine.conciliar(remessa) or {}
    except Exception as e:
        print("  falha:", type(e).__name__, e)
        continue
    resultados[remessa] = r

    print("  status_final :", r.get("status_final"))
    print("  score_final  :", r.get("score_final"))

    detalhe = r.get("detalhe_score") or {}
    if detalhe:
        print("  detalhe_score:")
        for criterio, valor in detalhe.items():
            print("     %-16s %s" % (criterio, valor))
    else:
        print("  detalhe_score: vazio")

    j = r.get("lado_jadlog") or {}
    c = r.get("lado_cliente") or {}
    print("  JADLOG  : status %-18s score %-4s diferenca %s"
          % (j.get("status"), j.get("score"), num(j.get("diferenca"))))
    print("            motivo: %s" % str(j.get("motivo"))[:60])
    print("  CLIENTE : status %-18s score %-4s camada %s"
          % (c.get("status"), c.get("score"), c.get("camada")))
    print("            motivo: %s" % str(c.get("motivo"))[:60])
    quitados = c.get("quitados") or []
    print("            quitados: %d -> %s"
          % (len(quitados),
             ", ".join(str(q.get("numero_remessa")) for q in quitados[:8])))

print()
print("=" * 78)
print("3. SIMULACAO DE CORTE")
print("=" * 78)
print("  (apenas leitura: mostra o que aconteceria, nao altera nada)")
print()
for remessa, r in resultados.items():
    score = r.get("score_final")
    try:
        score = float(score)
    except (TypeError, ValueError):
        continue
    linha = "  %-18s score %5.0f  " % (remessa, score)
    for corte in CORTES:
        linha += "corte %d:%-4s " % (corte, "ok" if score >= corte else "rev")
    print(linha)

print()
print("=" * 78)
print("4. DISTRIBUICAO DE SCORE NAS REMESSAS EM REVISAO")
print("=" * 78)
em_revisao = list(getattr(config, "STATUS_EM_REVISAO", ()))
por_status = {}
for reg in db.listar():
    st = reg.get("status")
    if st not in em_revisao:
        continue
    s = reg.get("score")
    try:
        s = int(float(s))
    except (TypeError, ValueError):
        s = None
    por_status.setdefault(st, []).append((reg.get("numero_remessa"), s))

for st, itens in sorted(por_status.items()):
    notas = [s for _, s in itens if s is not None]
    resumo = ""
    if notas:
        resumo = " | score min %d / max %d / media %.0f" % (
            min(notas), max(notas), sum(notas) / len(notas))
    print("  %-24s %3d remessa(s)%s" % (st, len(itens), resumo))

print()
print("  faixas de score nas revisoes:")
faixas = {}
for st, itens in por_status.items():
    for _, s in itens:
        if s is None:
            continue
        faixa = "%d-%d" % (s // 10 * 10, s // 10 * 10 + 9)
        faixas[faixa] = faixas.get(faixa, 0) + 1
for faixa in sorted(faixas, key=lambda f: int(f.split("-")[0])):
    print("    %-8s %3d" % (faixa, faixas[faixa]))
