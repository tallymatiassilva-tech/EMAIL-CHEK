from pathlib import Path
import ast

ARQ = Path("persistence.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "def _valor_item" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")
if "_ultimo_evento" not in src:
    raise SystemExit("ABORTADO: _ultimo_evento ausente. Aplique antes o patch do historico.")

linhas = src.split("\n")
INI = '        status_anterior = atual.get("status")'
FIM = "        alterados.append(remessa)"

cands = [i for i, l in enumerate(linhas) if l.rstrip() == INI]
if len(cands) != 1:
    raise SystemExit("ABORTADO: linha de status_anterior (8 espacos) encontrada %dx." % len(cands))
ini = cands[0]

fins = [i for i, l in enumerate(linhas) if l.rstrip() == FIM and i > ini]
if not fins:
    raise SystemExit("ABORTADO: 'alterados.append(remessa)' nao encontrado apos o bloco.")
fim = fins[0]

NOVO = '''        status_anterior = atual.get("status")
        score_anterior = atual.get("score") or 0
        # Score real do motor. Antes era 100 fixo, o que registrava uma
        # combinacao unica (95) como se fosse match exato.
        score_novo = (
            resultado.get("score_final")
            or lado_cliente.get("score")
            or 100
        )
        valor_item = _valor_item(item)

        # Mesmo criterio do salvar_resultado: reprocessamento nao gera
        # evento. O pipeline reescreve a remessa como AGUARDANDO antes de
        # conciliar, entao comparar com o banco sempre difere.
        if _ultimo_evento(remessa) == (Status.CONFERIDO, score_novo):
            log.info("Remessa %s: quitacao ja registrada — sem evento novo", remessa)
            continue

        with cursor() as cur:
            cur.execute(
                """UPDATE reembolsos
                   SET status=?, score=?, data_atualizacao=?
                   WHERE numero_remessa=?""",
                (Status.CONFERIDO, score_novo, _agora(), remessa),
            )
            cur.execute(
                """INSERT INTO historico_conciliacao
                   (numero_remessa, status_anterior, status_novo,
                    score_anterior, score_novo, camada,
                    valor_quitado, diferenca, motivo, criado_em)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    remessa,
                    status_anterior,
                    Status.CONFERIDO,
                    score_anterior,
                    score_novo,
                    lado_cliente.get("camada"),
                    valor_item,
                    lado_cliente.get("diferenca"),
                    "Quitado por comprovante agrupado",
                    _agora(),
                ),
            )
        alterados.append(remessa)'''.split("\n")

linhas[ini:fim + 1] = NOVO
src = "\n".join(linhas)

HELPER = '''def _valor_item(item: dict) -> float:
    """Valor do reembolso de um item, com fallback.

    valor_reembolso_esperado vem da planilha do cliente e fica NULL quando
    a remessa entrou so pelos PDFs. Sem fallback, o historico gravava NULL
    em valor_quitado e a diferenca saia igual ao valor inteiro.
    """
    for chave in (
        "valor_reembolso_esperado",
        "valor_reembolso_cliente",
        "valor_guia",
    ):
        v = item.get(chave)
        if v is None:
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return 0.0


'''

ANCORA = "def salvar_quitacao_agrupada(resultado: dict) -> dict:"
if src.count(ANCORA) != 1:
    raise SystemExit("ABORTADO: ancora da funcao ambigua.")
src = src.replace(ANCORA, HELPER + ANCORA)

ast.parse(src)
bak = Path("persistence_antes_agrupada.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("salvar_quitacao_agrupada corrigido: score real, sem duplicata, valor e diferenca reais.")
