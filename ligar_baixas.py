"""Liga a tela baixas no roteador. Corrige o bug do TELAS de uma linha.

BUG ANTERIOR
  TELAS e uma lista de UMA linha. O script antigo fazia
  ultimo = tf - 1, apontando para a linha ANTERIOR, e quebrava o arquivo
  na linha 50. O compile() barrou a gravacao, entao nada foi corrompido.

O QUE FAZ
  1. Acrescenta "5. Baixas" em TELAS, antes do ].
  2. Acrescenta "5. Baixas": _tela_baixas em ROTAS.
  3. Define _tela_baixas() logo antes de def main().
  Trata lista de uma linha e lista multilinha.

ROTULO
  "5. Baixas", no padrao dos existentes ("1. Entrada", "2. Pendencias"...).
  O mesmo texto vai em TELAS e em ROTAS, porque main() faz
  ROTAS.get(tela) com o texto exato do radio.

IDEMPOTENTE
  Marcador "# >>> tela baixas".

USO
  python ligar_baixas.py            # mostra o diff
  python ligar_baixas.py --aplicar  # grava, com backup
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
TELA = Path("telas") / "baixas.py"
MARCA = "# >>> tela baixas"
ROTULO = "5. Baixas"

if not ALVO.is_file():
    sys.exit("main.py nao encontrado")
if not TELA.is_file():
    sys.exit("telas/baixas.py nao existe. Rode antes: "
             "python criar_tela.py telas/baixas.json")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

if MARCA in orig and re.search(r"['\"]%s['\"]" % re.escape(ROTULO), orig):
    print("ja ligado. Nada a fazer.")
    raise SystemExit(0)


def faixa_const(nome, fecha):
    ini = next((k for k, l in enumerate(linhas)
                if re.match(r"^%s\s*=" % nome, l)), None)
    if ini is None:
        return None, None
    for k in range(ini, len(linhas)):
        if linhas[k].rstrip().endswith(fecha):
            return ini, k
    return ini, None


print("=" * 74)
print("ANTES")
print("=" * 74)
ti, tf = faixa_const("TELAS", "]")
if ti is None:
    ti, tf = faixa_const("TELAS", ")")
ri, rf = faixa_const("ROTAS", "}")
for k in range(ti, tf + 1):
    print("%4d | %s" % (k + 1, linhas[k][:88]))
print()
for k in range(ri, rf + 1):
    print("%4d | %s" % (k + 1, linhas[ri + (k - ri)][:88]) if False else "")
for k in range(ri, rf + 1):
    print("%4d | %s" % (k + 1, linhas[k][:88]))

if ti is None or tf is None or ri is None or rf is None:
    sys.exit("nao localizei TELAS ou ROTAS")

# ---------------------------------------------------------------- TELAS
if any(re.search(r"['\"]%s['\"]" % re.escape(ROTULO), l)
       for l in linhas[ti:tf + 1]):
    print("\nTELAS ja contem %r" % ROTULO)
else:
    if ti == tf:
        # lista de UMA linha: insere antes do fechamento
        linha = linhas[ti]
        pos = max(linha.rfind("]"), linha.rfind(")"))
        if pos < 0:
            sys.exit("nao achei o fechamento de TELAS na linha %d" % (ti + 1))
        antes = linha[:pos].rstrip()
        if not antes.endswith(","):
            antes += ","
        linhas[ti] = antes + ' "%s"' % ROTULO + linha[pos:]
    else:
        ultimo = tf - 1
        while ultimo > ti and not linhas[ultimo].strip():
            ultimo -= 1
        if not linhas[ultimo].rstrip().endswith(","):
            linhas[ultimo] = linhas[ultimo].rstrip() + ","
        ind = re.match(r"^(\s*)", linhas[ultimo]).group(1)
        linhas.insert(tf, '%s"%s",' % (ind, ROTULO))

# ---------------------------------------------------------------- ROTAS
ri, rf = faixa_const("ROTAS", "}")
if any(re.search(r"['\"]%s['\"]\s*:" % re.escape(ROTULO), l)
       for l in linhas[ri:rf + 1]):
    print("ROTAS ja contem %r" % ROTULO)
else:
    modelo = next((k for k in range(ri + 1, rf + 1)
                   if re.search(r"['\"]:\s*\w", linhas[k])), None)
    if modelo is None:
        sys.exit("ROTAS parece vazio")
    ind = re.match(r"^(\s*)", linhas[modelo]).group(1)
    linhas.insert(rf, '%s"%s": _tela_baixas,' % (ind, ROTULO))

# ---------------------------------------------------------------- funcao
if MARCA not in orig:
    ini_main = next((k for k, l in enumerate(linhas)
                     if l.startswith("def main(")), None)
    if ini_main is None:
        sys.exit("def main() nao encontrado")
    linhas[ini_main:ini_main] = [
        MARCA,
        "def _tela_baixas():",
        '    """Tela gerada de telas/baixas.json pelo criar_tela.py."""',
        "    try:",
        "        from telas import renderizar",
        "    except Exception as e:",
        '        st.error("Nao consegui carregar telas/: %s" % e)',
        "        return",
        '    renderizar("baixas")',
        "",
        "",
    ]

novo = "\n".join(linhas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("DEPOIS")
print("=" * 74)
ti2, tf2 = faixa_const("TELAS", "]")
if ti2 is None:
    ti2, tf2 = faixa_const("TELAS", ")")
for k in range(ti2, tf2 + 1):
    print("%4d | %s" % (k + 1, linhas[k][:88]))
ri2, rf2 = faixa_const("ROTAS", "}")
for k in range(ri2, rf2 + 1):
    print("%4d | %s" % (k + 1, linhas[k][:88]))
for k, l in enumerate(linhas):
    if MARCA in l:
        for j in range(k, min(k + 10, len(linhas))):
            print("%4d | %s" % (j + 1, linhas[j][:88]))
        break

print()
print("  linhas: %d -> %d" % (len(orig.splitlines()), len(linhas)))

try:
    compile(novo, "main.py", "exec")
    print("  sintaxe: ok")
except SyntaxError as e:
    print("  sintaxe: ERRO linha %s: %s" % (e.lineno, e.msg))
    for k in range(max(0, (e.lineno or 1) - 4), min(len(linhas), (e.lineno or 1) + 3)):
        print("  %4d | %s" % (k + 1, linhas[k][:88]))
    raise SystemExit("NAO GRAVADO: o resultado nao compila")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python ligar_baixas.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_baixas_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
