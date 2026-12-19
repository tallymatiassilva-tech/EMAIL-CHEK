"""Adiciona "Pagamento agrupado" no detalhe da remessa (Pendencias).

CORRIGIDO EM RELACAO A TENTATIVA ANTERIOR
  _flash() usa st.session_state.mensagem como ATRIBUTO, com uma tupla
  (tipo, texto). Nao existe chave de dicionario. O patch agora usa o
  mesmo padrao do arquivo, em vez de inventar um.

DUAS SAIDAS
  Marcado    -> PAGAMENTO_AGRUPADO_CONFERIDO, que NAO esta em
                STATUS_EM_REVISAO: a remessa sai de Pendencias.
  Desmarcado -> PAGAMENTO_AGRUPADO, que ESTA em STATUS_EM_REVISAO:
                a remessa continua na fila, identificada como agrupada.

  A decisao vai para campos_manuais["status_manual"]. O botao
  "Limpar marcacao manual" que ja existe passa a remove-la.

O QUE FAZ
  1. Cria _classificar_agrupado(remessa) em nivel de modulo.
  2. Chama no fim de _detalhe(), depois do bloco Reprocessar/Limpar.

NAO ALTERA
  a lista de pendencias, o pipeline, o banco, nem o gerador de telas.

USO
  python classificar_agrupado2.py            # mostra
  python classificar_agrupado2.py --aplicar  # grava, com backup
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

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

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

print("=" * 74)
print("1. ESTADO ATUAL")
print("=" * 74)
print("  _detalhe: linhas %d-%d" % (detalhe.lineno, detalhe.end_lineno))

if acha(NOME):
    print()
    print("  %s ja existe. Ja aplicado. Nada a fazer." % NOME)
    raise SystemExit(0)

arg = detalhe.args.args[0].arg if detalhe.args.args else "remessa"
ultimo = detalhe.body[-1]
print("  parametro: %r" % arg)
print("  ultimo statement: %s (linha %d)" % (type(ultimo).__name__, ultimo.lineno))

if isinstance(ultimo, ast.Return):
    sys.exit("_detalhe termina em return: codigo novo nao rodaria. Nada gravado.")

# confirma que mensagem é atributo
txt_flash = ""
f = acha("_flash")
if f:
    txt_flash = ast.get_source_segment(orig, f) or ""
padrao = "st.session_state.mensagem" if "st.session_state.mensagem" in txt_flash else None
print("  padrao de flash: %s" % (padrao or "NAO CONFIRMADO"))
if not padrao:
    sys.exit("_flash nao usa st.session_state.mensagem. Cole a saida.")

# ---------------------------------------------------------------- funcao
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
    "    'Limpar marcacao manual' a remove e o PDF volta a mandar.",
    '    """',
    "    import json",
    "    from datetime import datetime",
    "",
    "    from config import Status",
    "",
    "    st.divider()",
    '    st.caption("Classificacao manual de conciliacao")',
    '    conferido = st.checkbox(',
    '        "Ja conferido: retirar das pendencias",',
    "        value=True,",
    '        key="agrup_conf_%s" % %s,' % ("%s", arg),
    "    )",
    "    if not st.button(",
    '        "Pagamento agrupado",',
    '        key="agrup_btn_%s" % %s,' % ("%s", arg),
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
    '        st.session_state.mensagem = (',
    '            "error", "Nao consegui classificar: %s" % e)',
    "        st.rerun()",
    "",
    "    st.session_state.remessa_aberta = None",
    "    st.session_state.mensagem = (",
    '        "success",',
    '        "%s classificada como %s." % (%s, novo),' % ("%s", "%s", arg),
    "    )",
    "    st.rerun()",
]

CHAMADA = ["    %s(%s)" % (NOME, arg)]

ind = detalhe.end_lineno
novas = linhas[:ind] + CHAMADA + NOVA + linhas[ind:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("2. DEPOIS")
print("=" * 74)
for k, l in enumerate(novas, 1):
    if l.strip() == "%s(%s)" % (NOME, arg) or l.startswith("def %s(" % NOME):
        for j in range(max(0, k - 2), min(k + 3, len(novas))):
            print("%4d |%s" % (j + 1, novas[j][:86]))
        print()

print("  linhas: %d -> %d" % (len(linhas), len(novas)))

# ---------------------------------------------------------------- validacao
print()
print("=" * 74)
print("3. VALIDACAO")
print("=" * 74)
try:
    a2 = ast.parse(novo)
    print("  sintaxe          : ok")
except SyntaxError as e:
    print("  sintaxe          : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

fns = {n.name: (n.lineno, n.end_lineno) for n in a2.body
       if isinstance(n, ast.FunctionDef)}

if NOME not in fns:
    raise SystemExit("NAO GRAVADO: funcao nao ficou no nivel do modulo")
print("  nivel de modulo  : ok (linha %d)" % fns[NOME][0])

i_d, f_d = fns["_detalhe"]
chamadas = [n.lineno for n in ast.walk(a2)
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == NOME]
dentro = [l for l in chamadas if i_d <= l <= f_d]
if not dentro:
    raise SystemExit("NAO GRAVADO: chamada fora de _detalhe")
print("  dentro de _detalhe: ok (linha %d)" % dentro[0])

fonte_fn = ast.get_source_segment(novo, next(
    n for n in a2.body if isinstance(n, ast.FunctionDef) and n.name == NOME)) or ""
for dep, cond in (("pipeline._ler_campos_manuais", "pipeline."),
                  ("db.cursor", "db.cursor"),
                  ("st.session_state.mensagem", "mensagem")):
    print("  usa %-30s: %s" % (dep, "ok" if cond in fonte_fn else "FALTA"))

if "--aplicar" not in sys.argv:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python classificar_agrupado2.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_agrup2_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
