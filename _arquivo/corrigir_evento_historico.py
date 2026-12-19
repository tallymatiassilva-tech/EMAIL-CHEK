from pathlib import Path
import ast

ARQ = Path("persistence.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_ultimo_evento" in src:
    raise SystemExit("ABORTADO: correcao ja aplicada.")

HELPER = '''def _ultimo_evento(remessa: str):
    """(status_novo, score_novo) do ultimo evento gravado para a remessa.

    O pipeline reescreve a remessa como AGUARDANDO antes de conciliar, para
    ela entrar na fila de pendentes. Isso faz o banco parecer sempre
    diferente do resultado e toda reanalise gerava uma linha nova de
    historico com a mesma transicao. O ultimo evento e a memoria do que ja
    foi registrado.
    """
    try:
        with cursor() as cur:
            cur.execute(
                """SELECT status_novo, score_novo FROM historico_conciliacao
                   WHERE numero_remessa=? ORDER BY id DESC LIMIT 1""",
                (remessa,),
            )
            linha = cur.fetchone()
            if not linha:
                return None
            return (linha["status_novo"], linha["score_novo"])
    except Exception:
        return None


'''

A1 = ('def salvar_resultado(resultado: dict) -> dict:\n')
A2 = ('    # Registra no histórico apenas quando o estado de negócio mudou.\n'
      '    # Atualização só de CNPJ não gera linha nova de auditoria.\n'
      '    if not estado_igual:\n')
A3 = ('    if estado_igual:\n'
      '        log.info(\n'
      '            "Remessa %s: CNPJ atualizado (status mantido em %s)",\n')

N2 = ('    # Registra no histórico apenas quando o estado de negócio mudou.\n'
      '    # Atualização só de CNPJ não gera linha nova de auditoria.\n'
      '    # Reprocessamento também não: o reset para AGUARDANDO faz o banco\n'
      '    # sempre parecer diferente, então a referência é o último evento.\n'
      '    _evento_igual = _ultimo_evento(remessa) == (status_novo, score_novo)\n'
      '    if not estado_igual and not _evento_igual:\n')
N3 = ('    if estado_igual or _evento_igual:\n'
      '        log.info(\n'
      '            "Remessa %s: estado já registrado em %s — sem evento novo",\n')

for nome, ancora in (("A1", A1), ("A2", A2), ("A3", A3)):
    n = src.count(ancora)
    if n != 1:
        raise SystemExit("ABORTADO: ancora %s encontrada %dx." % (nome, n))

src = src.replace(A1, HELPER + A1)
src = src.replace(A2, N2)
src = src.replace(A3, N3)

ast.parse(src)
bak = Path("persistence_antes_evento.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("_ultimo_evento inserido; historico so grava transicao inedita.")
