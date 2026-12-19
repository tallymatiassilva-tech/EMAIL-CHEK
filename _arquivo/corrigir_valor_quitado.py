from pathlib import Path
import ast

ARQ = Path("conciliation_engine.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_valor_item" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

A1 = '    soma = _soma([r.get("valor_reembolso_esperado") or 0 for r in quitados])'
N1 = "    soma = _soma([_valor_item(r) for r in quitados])"

A2 = ('        total_pendente = _soma(\n'
      '            [r.get("valor_reembolso_esperado") or 0 for r in pendentes]\n'
      '        )')
N2 = "        total_pendente = _soma([_valor_item(r) for r in pendentes])"

HELPER = '''def _valor_item(item: dict) -> float:
    """Valor de reembolso de um item, com fallback quando o esperado falta.

    valor_reembolso_esperado vem da planilha do cliente. Remessa que entrou
    so pelos PDFs nao tem esse campo, e o "or 0" antigo zerava a soma: o
    valor_quitado virava 0 e a diferenca ficava igual ao valor inteiro do
    comprovante (28.47 de 28.47), escondendo que o match estava correto.

    Ordem de preferencia:
    1. valor_reembolso_esperado  - referencial do cliente, quando existe
    2. valor_reembolso_cliente   - o que o cliente devolveu de fato
    3. valor_guia                - valor original da guia

    Devolve 0.0 quando nenhum valor e utilizavel.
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

for nome, a in (("A1", A1), ("A2", A2)):
    n = src.count(a)
    if n != 1:
        raise SystemExit("ABORTADO: ancora %s encontrada %dx." % (nome, n))

ANCORA = "def _resultado(status, camada, score, quitados, valor, motivo) -> dict:"
if src.count(ANCORA) != 1:
    raise SystemExit("ABORTADO: ancora do helper e ambigua.")

src = src.replace(ANCORA, HELPER + ANCORA)
src = src.replace(A1, N1)
src = src.replace(A2, N2)

ast.parse(src)

bak = Path("conciliation_antes_valor.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("_valor_item inserido; soma e total_pendente usam fallback.")
print("backup:", bak.name)
