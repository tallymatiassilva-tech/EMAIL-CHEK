"""Adiciona "Pagamento agrupado" no detalhe da remessa (Pendencias).

CORRIGIDO
  A versao anterior quebrou em ValueError por aninhar % em string que ja
  tinha %s literal. Agora as linhas que contem %s usam concatenacao, sem
  operador de formatacao.

DUAS SAIDAS
  Marcado    -> PAGAMENTO_AGRUPADO_CONFERIDO, que NAO esta em
                STATUS_EM_REVISAO: a remessa sai das Pendencias.
  Desmarcado -> PAGAMENTO_AGRUPADO, que ESTA em STATUS_EM_REVISAO:
                a remessa continua na fila, identificada como agrupada.

  A decisao vai para campos_manuais["status_manual"].

PONTOS CONFIRMADOS NA INSPECAO
  _detalhe termina em 'with' na linha 703, nao em return: o fim serve.
  _flash le st.session_state.mensagem como tupla (tipo, texto).
  pipeline._ler_campos_manuais ja existe (linha 701).

USO
  python classificar_agrupado3.py            # mostra
  python classificar_agrupado3.py --aplicar  # grava, com backup
"""
import ast
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
NOME = "_classificar_agrupado"

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arvore = ast.parse(orig)


def acha(nome):
    for n in arvore.body:
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            return n
    return None


detalhe = acha("_detalhe")
if detalhe is None:
    sys.exit("_detalhe nao encontrado")

if acha(NOME):
    print("%s ja existe. Ja aplicado." % NOME)
    raise SystemExit(0)

arg = detalhe.args.args[0].arg if detalhe.args.args else "remessa"
if isinstance(detalhe.body[-1], ast.Return):
    sys.exit("_detalhe termina em return. Nada gravado.")

ind = " " * detalhe.body[0].col_offset

print("=" * 74)
print("1. ESTADO ATUAL")
print("=" * 74)
print("  _detalhe: linhas %d-%d" % (detalhe.lineno, detalhe.end_lineno))
print("  parametro: %r | indentacao do corpo: %d" % (arg, len(ind)))

# ---------------------------------------------------------------- funcao
# Linhas com %s literal sao montadas por concatenacao, nunca por %.
NOVA = [
    "",
    "",
    "def %s(%s: str):" % (NOME, arg),
    '    """Classifica a remessa como pagamento agrupado, por decisao manual.',
    "",
    "    Marcado    -> PAGAMENTO_AGRUPADO_CONFERIDO, fora de STATUS_EM_REVISAO:",
    "                  a remessa sai das Pendencias.",
    "    Desmarcado -> PAGAMENTO_AGRUPADO, dentro de STATUS_EM_REVISAO:",
    "                  a remessa continua na fila, identificada como agrupada.",
    "",
    "    A decisao fica em campos_manuais['status_manual']. O botao",
    "    'Limpar marcacao manual' a remove, mas nao devolve o status anterior.",
    '    """',
    "    import json",
    "    from datetime import datetime",
    "",
    "    from config import Status",
    "",
    "    st.divider()",
    '    st.caption("Classificacao manual de conciliacao")',
    "    conferido = st.checkbox(",
    '        "Ja conferido: retirar das pendencias",',
    "        value=True,",
    '        key="agrup_conf_%s" % ' + arg + ",",
    "    )",
    "    if not st.button(",
    '        "Pagamento agrupado",',
    '        key="agrup_btn_%s" % ' + arg + ",",
    "    ):",
    "        return",
    "",
    "    novo = Status.AGRUPADO_CONF if conferido else Status.AGRUPADO",
    "    try:",
    "        manuais = pipeline._ler_campos_manuais(%s) or {}" % arg,
    '        manuais["status_manual"] = novo',
    "        with db.cursor() as cur:",
    "            cur.execute(",
    '                "UPDATE reembolsos SET status=?, campos_manuais=?, "',
    '                "data_atualizacao=? WHERE numero_remessa=?",',
    "                (",
    "                    novo,",
    "                    json.dumps(manuais, ensure_ascii=False, default=str),",
    '                    datetime.now().isoformat(timespec="seconds"),',
    "                    %s," % arg,
    "                ),",
    "            )",
    "    except Exception as e:",
    "        st.session_state.mensagem = (",
    '            "error", "Nao consegui classificar: %s" % e)',
    "        st.rerun()",
    "",
    "    st.session_state.remessa_aberta = None",
    "    st.session_state.mensagem = (",
    '        "success",',
    "        " + arg + ' + " classificada como " + novo + ".",',
    "    )",
    "    st.rerun()",
]

CHAMADA = [ind + "%s(%s)" % (NOME, arg)]

fim = detalhe.end_lineno
novas = linhas[:fim] + CHAMADA + NOVA + linhas[fim:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("2. DEPOIS")
print("=" * 74)
for k, l in enumerate(novas, 1):
    if l.strip() == "%s(%s)" % (NOME, arg) or l.startswith("def %s(" % NOME):
        for j in range(max(0, k - 2), min(k + 3, len(novas))):
            print("%4d |%s" % (j + 1, novas[j][:84]))
        print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

# ---------------------------------------------------------------- validacao
print()
print("=" * 74)
print("3. VALIDACAO")
print("=" * 74)
try:
    a2 = ast.parse(novo)
    print("  sintaxe            : ok")
except SyntaxError as e:
    print("  sintaxe            : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

fns = {n.name: (n.lineno, n.end_lineno) for n in a2.body
       if isinstance(n, ast.FunctionDef)}

if NOME not in fns:
    raise SystemExit("NAO GRAVADO: funcao nao ficou no nivel do modulo")
print("  nivel de modulo    : ok (linha %d)" % fns[NOME][0])

i_d, f_d = fns["_detalhe"]
ch = [n.lineno for n in ast.walk(a2)
      if isinstance(n, ast.Call) and getattr(n.func, "id", "") == NOME]
dentro = [l for l in ch if i_d <= l <= f_d]
if not dentro:
    raise SystemExit("NAO GRAVADO: chamada fora de _detalhe")
print("  dentro de _detalhe : ok (linha %d)" % dentro[0])

seg = ast.get_source_segment(novo, next(
    n for n in a2.body if isinstance(n, ast.FunctionDef) and n.name == NOME)) or ""
for rot, cond in (
    ("pipeline._ler_campos_manuais", "pipeline._ler_campos_manuais"),
    ("db.cursor", "db.cursor"),
    ("status_manual", "status_manual"),
    ("st.session_state.mensagem", "st.session_state.mensagem"),
):
    print("  usa %-28s: %s" % (rot, "ok" if cond in seg else "FALTA"))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python classificar_agrupado3.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_agrup3_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
