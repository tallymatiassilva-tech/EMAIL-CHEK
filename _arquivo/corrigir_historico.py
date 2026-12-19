from pathlib import Path
import ast

ARQ = Path("pipeline.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_estado_existente" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

A1 = '    if conferencia["completa"]:\n        motivo = None\n'
N1 = (
    "    # Le o estado atual ANTES de montar o registro. Este dicionario e\n"
    "    # gravado antes da conciliacao, e zerar status/score destruia o\n"
    "    # estado anterior: o salvar_resultado lia AGUARDANDO de novo e\n"
    "    # registrava no historico uma transicao que nunca aconteceu.\n"
    "    _anterior_status, _anterior_score = _estado_existente(remessa)\n"
    "\n" + A1
)

A2 = "        status = Status.AGUARDANDO\n"
N2 = "        status = _anterior_status or Status.AGUARDANDO\n"

A3 = ('    registro = {\n'
      '        "numero_remessa": remessa,\n'
      '        "status": status,\n'
      '        "score": 0,\n')
N3 = ('    registro = {\n'
      '        "numero_remessa": remessa,\n'
      '        "status": status,\n'
      '        "score": _anterior_score or 0,\n')

for nome, a in (("A1", A1), ("A2", A2), ("A3", A3)):
    n = src.count(a)
    if n != 1:
        raise SystemExit("ABORTADO: ancora %s encontrada %dx." % (nome, n))

HELPER = ('def _estado_existente(remessa: str):\n'
          '    """Status e score que a remessa ja tem no banco.\n'
          '\n'
          '    Devolve (None, None) quando a remessa ainda nao existe ou a\n'
          '    consulta falha. Falhar aqui nao pode derrubar o pipeline: a\n'
          '    remessa e tratada como nova.\n'
          '    """\n'
          '    try:\n'
          '        from database import get_conn\n'
          '        conn = get_conn()\n'
          '        cur = conn.execute(\n'
          '            "SELECT status, score FROM reembolsos WHERE numero_remessa=?",\n'
          '            (remessa,),\n'
          '        )\n'
          '        linha = cur.fetchone()\n'
          '        if not linha:\n'
          '            return None, None\n'
          '        return linha[0], linha[1]\n'
          '    except Exception:\n'
          '        return None, None\n'
          '\n'
          '\n')

ANCHOR = "def _montar_registro("
n = src.count(ANCHOR)
if n != 1:
    raise SystemExit("ABORTADO: ancora do helper encontrada %dx." % n)

src = src.replace(ANCHOR, HELPER + ANCHOR)
src = src.replace(A1, N1)
src = src.replace(A2, N2)
src = src.replace(A3, N3)

ast.parse(src)

bak = Path("pipeline_antes_historico.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("helper _estado_existente inserido; status e score preservados.")
print("backup:", bak.name)
