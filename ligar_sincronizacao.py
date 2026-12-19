"""Liga o botao Gravar a sincronizacao com Excel e Google Sheets.

ALTERA APENAS telas/baixas.py
  1. depois de con.commit() em gravar(): chama a sincronizacao e guarda
     o resultado em st.session_state["_sinc_baixa"].
  2. no inicio de render(): mostra o resultado, uma linha de aviso.

POR QUE session_state
  gravar() termina em st.rerun(), que descarta tudo que foi desenhado na
  mesma execucao. Mensagem desenhada antes do rerun nunca aparece. O
  padrao correto e guardar o resultado e mostrar na execucao seguinte,
  igual ao _flash() do main.py.

POR QUE DEPOIS DO COMMIT
  O banco precisa estar gravado antes de qualquer chamada de rede. E
  depois do commit a transacao ja fechou, entao a conexao aberta durante
  o envio nao segura lock.

NAO ALTERA
  a SQL, os campos, o formulario, o main.py nem o criar_tela.py.

IDEMPOTENTE
  marcador "# >>> sincroniza apos gravar"

USO
  python ligar_sincronizacao.py            # mostra, nao grava
  python ligar_sincronizacao.py --aplicar  # grava, com backup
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
ALVO = Path("telas") / "baixas.py"
SINC = Path("sincronizar.py")
MARCA = "# >>> sincroniza apos gravar"

if not SINC.is_file():
    sys.exit("crie sincronizar.py primeiro")
if not ALVO.is_file():
    sys.exit("telas/baixas.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

if MARCA in orig:
    print("ja ligado (marcador presente). Nada a fazer.")
    raise SystemExit(0)

arvore = ast.parse(orig)


def faixa(nome):
    for n in arvore.body:
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            return n.lineno - 1, n.end_lineno
    return None, None


ini_g, fim_g = faixa("gravar")
ini_r, fim_r = faixa("render")
if ini_g is None or ini_r is None:
    sys.exit("nao localizei gravar() ou render()")

print("=" * 74)
print("1. ESTADO ATUAL")
print("=" * 74)
print("  gravar(): linhas %d-%d" % (ini_g + 1, fim_g))
print("  render(): linhas %d-%d" % (ini_r + 1, fim_r))

# ---------------------------------------------------------------- commit
idx_commit = None
for k in range(ini_g, fim_g):
    if re.match(r"^\s*con\.commit\(\)\s*$", linhas[k]):
        idx_commit = k
        break
if idx_commit is None:
    sys.exit("con.commit() nao encontrado dentro de gravar()")

ind_g = re.match(r"^(\s*)", linhas[idx_commit]).group(1)
print("  con.commit() na linha %d, indentacao %d" % (idx_commit + 1, len(ind_g)))

# ---------------------------------------------------------------- render
ind_r = None
for k in range(ini_r + 1, fim_r):
    if linhas[k].strip():
        ind_r = re.match(r"^(\s*)", linhas[k]).group(1)
        break
if ind_r is None:
    sys.exit("render() sem corpo")

# ---------------------------------------------------------------- blocos
BLOCO_G = [
    (0, MARCA),
    (0, "try:"),
    (1, "from sincronizar import apos_baixa"),
    (1, ""),
    (1, 'st.session_state["_sinc_baixa"] = apos_baixa()'),
    (0, "except Exception as _e_sinc:"),
    (1, 'st.session_state["_sinc_baixa"] = {'),
    (2, '"ok": False, "erros": [str(_e_sinc)]}'),
]

BLOCO_R = [
    (0, MARCA + " (aviso)"),
    (0, '_sinc = st.session_state.pop("_sinc_baixa", None)'),
    (0, "if _sinc:"),
    (1, "_alvo_sinc = container if container is not None else st"),
    (1, 'if _sinc.get("ok"):'),
    (2, '_alvo_sinc.success('),
    (3, '"Baixa gravada. Excel e planilha atualizados.")'),
    (1, "else:"),
    (2, '_alvo_sinc.warning('),
    (3, '"Baixa gravada no banco. Sincronizacao pendente: %s"'),
    (3, '% "; ".join(_sinc.get("erros") or []))'),
]


def render_bloco(bloco, base):
    saida = []
    for nivel, texto in bloco:
        saida.append((base + "    " * nivel + texto) if texto else "")
    return saida


novas = list(linhas)

# insere depois do commit (de baixo para cima para nao deslocar indices)
novas[idx_commit + 1:idx_commit + 1] = render_bloco(BLOCO_G, ind_g)

# reencontra render() no texto novo
ini_r2 = next(k for k, l in enumerate(novas) if l.startswith("def render("))
novas[ini_r2 + 1:ini_r2 + 1] = render_bloco(BLOCO_R, ind_r)

novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("2. DEPOIS")
print("=" * 74)
for k, l in enumerate(novas, 1):
    if MARCA in l:
        for j in range(k - 1, min(k + 8, len(novas))):
            print("%4d | %s" % (j + 1, novas[j][:88]))
        print()

print("  linhas: %d -> %d" % (len(linhas), len(novas)))

# ---------------------------------------------------------------- validacao
try:
    arvore2 = ast.parse(novo)
    print("  sintaxe: ok")
except SyntaxError as e:
    print("  sintaxe: ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

fx = {}
for n in arvore2.body:
    if isinstance(n, ast.FunctionDef) and n.name in ("gravar", "render"):
        fx[n.name] = (n.lineno, n.end_lineno)

marcas = [k + 1 for k, l in enumerate(novas) if MARCA in l]
print("  marcadores: %s" % marcas)
if len(marcas) != 2:
    raise SystemExit("NAO GRAVADO: esperava 2 marcadores, achei %d" % len(marcas))

g_ok = fx["gravar"][0] <= marcas[0] <= fx["gravar"][1]
r_ok = fx["render"][0] <= marcas[1] <= fx["render"][1]
print("  marcador 1 dentro de gravar(): %s" % ("ok" if g_ok else "FALHOU"))
print("  marcador 2 dentro de render(): %s" % ("ok" if r_ok else "FALHOU"))
if not (g_ok and r_ok):
    raise SystemExit("NAO GRAVADO: marcador fora da funcao esperada")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python ligar_sincronizacao.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_sinc_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
