import pipeline, persistence as ps, database as db

A, B = "TESTE0000000001", "TESTE0000000002"

def limpar():
    with db.cursor() as cur:
        cur.execute("DELETE FROM historico_conciliacao WHERE numero_remessa IN (?,?)", (A, B))
        cur.execute("DELETE FROM reembolsos WHERE numero_remessa IN (?,?)", (A, B))

def contar(remessa):
    with db.cursor() as cur:
        cur.execute("SELECT COUNT(*) c FROM historico_conciliacao WHERE numero_remessa=?", (remessa,))
        return cur.fetchone()["c"]

def estado(remessa):
    r = db.buscar_por_remessa(remessa)
    return r["status"], r["score"]

limpar()
try:
    for n in (A, B):
        db.upsert_reembolso({
            "numero_remessa": n,
            "cliente": "TESTE AGRUPAMENTO",
            "cnpj_cliente": "00000000000191",
            "valor_guia": 28.47,
            "status": "AGUARDANDO_REEMBOLSO",
        })

    # valor_reembolso_esperado=None de proposito: forca o fallback do
    # _valor_item, que era o campo nulo que zerava o valor_quitado.
    resultado = {
        "numero_remessa": A,
        "status_final": "CONFERIDO",
        "score_final": 95,
        "lado_cliente": {
            "status": "CONFERIDO",
            "camada": "COMBINACAO_UNICA",
            "score": 95,
            "diferenca": 0.0,
            "valor_comprovante": 56.94,
            "quitados": [
                {"numero_remessa": A, "valor_reembolso_esperado": None, "valor_reembolso_cliente": 28.47},
                {"numero_remessa": B, "valor_reembolso_esperado": None, "valor_reembolso_cliente": 28.47},
            ],
        },
    }

    print("1. estado inicial  :", estado(A), estado(B))
    retorno = ps.salvar_quitacao_agrupada(resultado)
    print("2. retorno         :", retorno)
    print("3. estado apos     :", estado(A), estado(B))

    assert estado(A) == ("CONFERIDO", 95), "A nao ficou CONFERIDO/95"
    assert estado(B) == ("CONFERIDO", 95), "B nao ficou CONFERIDO/95"
    assert retorno.get("quitados") == [A, B], "quitados inesperado"

    print("4. historico       :", contar(A), "linha(s) em A,", contar(B), "em B")
    assert contar(A) == 1 and contar(B) == 1, "historico duplicou ou nao gravou"

    with db.cursor() as cur:
        cur.execute("SELECT valor_quitado, score_novo FROM historico_conciliacao WHERE numero_remessa=?", (A,))
        h = dict(cur.fetchone())
    print("5. historico A     :", h)
    assert h["valor_quitado"] == 28.47, "valor_quitado nao usou o fallback"
    assert h["score_novo"] == 95, "score gravado nao e o real"

    ps.salvar_quitacao_agrupada(resultado)
    print("6. apos 2a chamada :", contar(A), "linha(s) em A,", contar(B), "em B")
    assert contar(A) == 1 and contar(B) == 1, "duplicou no reprocessamento"

    print()
    print("OK: agrupamento grava score real, valor real e nao duplica.")
finally:
    limpar()
    print("limpeza: remessas de teste removidas")
    print("sobrou no banco:", db.listar() and len(db.listar()), "remessa(s)")
