"""Adiciona a acao "Pagamento agrupado" na tela de Pendencias.

POR QUE DUAS SAIDAS
  Status.AGRUPADO esta DENTRO de STATUS_EM_REVISAO: classificar como
  AGRUPADO mantem a remessa na fila.
  Status.AGRUPADO_CONF NAO esta na lista: tira a remessa das Pendencias.
  A caixa de marcar escolhe qual das duas gravar.

O QUE FAZ
  1. Cria _classificar_agrupado(remessa) no nivel do modulo, com
     checkbox + botao.
  2. Grava a decisao em campos_manuais como status_manual.
  3. Chama a funcao no fim de _detalhe().
  4. Usa a mesma chave de flash que _flash() usa.

ABORTA SEM GRAVAR SE
  - _detalhe terminar em return (o codigo novo nunca rodaria)
  - nao for possivel descobrir a chave de flash do _flash()
  - a sintaxe nao compilar

USO
  python classificar_agrupado.py            # mostra
  python classificar_agrupado.py --aplicar  # grava, com backup
"""
import ast
import re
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
NOME_FN = "_classificar_agrupado"

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arvore = ast.parse(orig)


def acha_fn(nome):
    for n in arvore.body:
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            return n
    return None


def mostra(n):
    seg = ast.get_source_segment(orig, n) or ""
    return "\n".join("  | " + l for l in seg.splitlines())


detalhe = acha_fn("_detalhe")
flash = acha_fn("_flash")
pend = acha_fn("_tela_pendencias")

print("=" * 74)
print("1. ESTADO ATUAL")
print("=" * 74)
for rot, n in (("_flash", flash), ("_detalhe", detalhe), ("_tela_pendencias", pend)):
    print("  %-16s %s" % (rot, "linhas %d-%d" % (n.lineno, n.end_lineno) if n else "AUSENTE"))

if detalhe is None or flash is None:
    sys.exit("preciso de _detalhe e _flash no main.py")

if acha_fn(NOME_FN):
    print()
    print("  %s ja existe. Ja aplicado. Nada a fazer." % NOME_FN)
    raise SystemExit(0)

print()
print("=" * 74)
print("2. _detalhe()")
print("=" * 74)
print(mostra(detalhe))

print()
print("=" * 74)
print("3. _flash()")
print("=" * 74)
print(mostra(flash))

# ---------------------------------------------------------------- pre-requisitos
arg_detalhe = detalhe.args.args[0].arg if detalhe.args.args else None
if not arg_detalhe:
    sys.exit("_detalhe nao tem parametro: nao sei o nome da remessa")

ultimo = detalhe.body[-1]
if isinstance(ultimo, ast.Return):
    print()
    print("  _detalhe termina em return na linha %d." % ultimo.lineno)
    print("  Codigo inserido no fim nao rodaria. Nada gravado.")
    print("  Cole a saida acima e eu escolho outro ponto.")
    raise SystemExit(0)

seg_flash = ast.get_source_segment(orig, flash) or ""
chaves = re.findall(r'session_state(?:\.pop|\.get)?\(\s*["\']([A-Za-z0-9_]+)["\']', seg_flash)
if not chaves:
    chaves = re.findall(r'session_state\[\s*["\']([A-Za-z0-9_]+)["\']\s*\]', seg_flash)
if not chaves:
    print()
    print("  Nao descobri a chave de flash em _flash(). Nada gravado.")
    print("  Cole a saida acima e eu ajusto.")
    raise SystemExit(0)
CHAVE = chaves[0]
print()
print("  parametro de _detalhe : %r" % arg_detalhe)
print("  chave de flash        : %r" % CHAVE)
print("  fim de _detalhe       : linha %d (nao e return)" % ultimo.lineno)

# ---------------------------------------------------------------- funcao nova
NOVA = [
    "",
    "def %s(%s):" % (NOME_FN, arg_detalhe),
    '    """Classifica a remessa como pagamento agrupado, por decisao manual.',
    "",
    "    Marcado   -> PAGAMENTO_AGRUPADO_CONFERIDO, que nao esta em",
    "                 STATUS_EM_REVISAO: a remessa sai das Pendencias.",
    "    Desmarcado-> PAGAMENTO_AGRUPADO, que esta em STATUS_EM_REVISAO:",
    "                 a remessa continua na fila, identificada como agrupada.",
    "",
    "    A decisao fica em campos_manuais.status_manual, para distinguir",
    "    classificacao humana de resultado da leitura dos documentos.",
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
    '        key="agrup_conf_%s" % %s,' % ("%s", arg_detalhe),
    "    )",
    "    if not st.button(",
    '        "Pagamento agrupado",',
    '        key="agrup_btn_%s" % %s,' % ("%s", arg_detalhe),
    "    ):",
    "        return",
    "",
    "    novo = Status.AGRUPADO_CONF if conferido else Status.AGRUPADO",
    "    try:",
    "        import database as _db",
    "",
    "        with _db.cursor() as _cur:",
    '            _cur.execute(',
    '                "SELECT campos_manuais FROM reembolsos "',
    '                "WHERE numero_remessa=?",',
    "                (%s,)," % arg_detalhe,
    "            )",
    "            linha = _cur.fetchone()",
    "            manuais = {}",
    '            if linha and linha["campos_manuais"]:',
    "                try:",
    '                    manuais = json.loads(linha["campos_manuais"])',
    "                except (ValueError, TypeError):",
    "                    manuais = {}",
    '            manuais["status_manual"] = novo',
    "            _cur.execute(",
    '                "UPDATE reembolsos SET status=?, campos_manuais=?, "',
    '                "data_atualizacao=? WHERE numero_remessa=?",',
    "                (",
    "                    novo,",
    "                    json.dumps(manuais, ensure_ascii=False, default=str),",
    '                    datetime.now().isoformat(timespec="seconds"),',
    "                    %s," % arg_detalhe,
    "                ),",
    "            )",
    "    except Exception as e:",
    '        st.error("Nao consegui classificar: %s" % e)',
    "        return",
    "",
    "    st.session_state.remessa_aberta = None",
    '    st.session_state["%s"] = "%s classificada como %s." % (' % (CHAVE, "%s", "%s"),
    "        %s, novo)" % arg_detalhe,
    "    st.rerun()",
    "",
]

novas = list(linhas)

# insere a funcao antes de _tela_pendencias
alvo = pend.lineno - 1
novas[alvo:alvo] = NOVA

# chama no fim de _detalhe (indices se deslocaram pela insercao acima)
desloc = len(NOVA) if pend.lineno > detalhe.end_lineno else 0
fim = detalhe.end_lineno + desloc
novas[fim:fim] = ["    %s(%s)" % (NOME_FN, arg_detalhe)]

novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("4. DEPOIS")
print("=" * 74)
for k, l in enumerate(novas, 1):
    if l.startswith("def %s(" % NOME_FN) or l.strip() == "%s(%s)" % (NOME_FN, arg_detalhe):
        for j in range(k - 1, min(k + 4, len(novas))):
            print("%4d |%s" % (j + 1, novas[j][:88]))
        print()

print("  linhas: %d -> %d" % (len(linhas), len(novas)))

# ---------------------------------------------------------------- validacao
try:
    arvore2 = ast.parse(novo)
    print("  sintaxe: ok")
except SyntaxError as e:
    print("  sintaxe: ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

fns = {n.name: (n.lineno, n.end_lineno) for n in arvore2.body
       if isinstance(n, ast.FunctionDef)}
if NOME_FN not in fns:
    raise SystemExit("NAO GRAVADO: funcao nao ficou no nivel do modulo")
print("  nivel de modulo: ok (linha %d)" % fns[NOME_FN][0])

i_d, f_d = fns["_detalhe"]
chamadas = [n.lineno for n in ast.walk(arvore2)
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == NOME_FN]
dentro = [l for l in chamadas if i_d <= l <= f_d]
if not dentro:
    raise SystemExit("NAO GRAVADO: chamada nao caiu dentro de _detalhe")
print("  chamada dentro de _detalhe: ok (linha %d)" % dentro[0])

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python classificar_agrupado.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_agrupado_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
