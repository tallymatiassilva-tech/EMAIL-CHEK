"""Liga o painel ao vivo e o controle de baixa no main.py.

DUAS INSERCOES
  1. Em _detalhe: controle_baixa(remessa, row), antes dos botoes
     Reprocessar / Limpar marcacao.
  2. Em _tela_consulta: painel_ao_vivo(), logo apos a docstring.

GARANTIAS
  - Idempotente: se o marcador ja existe, nao duplica.
  - compile() antes de gravar: nao grava arquivo que nao compila.
  - Backup main.py.bak_painel_<timestamp>.
  - Se _tela_consulta nao existir, pula essa insercao e avisa.

USO
  python instalar_painel.py            # so mostra
  python instalar_painel.py --aplicar  # grava
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
FIM_RE = re.compile(r"^(def |class |if __name__|[A-Z_][A-Z_0-9]{2,}\s*=)")


def faixa(nome):
    ini = next((k for k, l in enumerate(linhas)
                if re.match(r"^def %s\(" % nome, l)), None)
    if ini is None:
        return None, None
    fim = next((k for k in range(ini + 1, len(linhas))
                if FIM_RE.match(linhas[k])), len(linhas))
    return ini, fim


alteracoes = []

# 1. controle de baixa em _detalhe
if "controle_baixa(" in orig:
    print("1. controle_baixa        ja presente - pulado")
else:
    ini, fim = faixa("_detalhe")
    if ini is None:
        print("1. controle_baixa        _detalhe nao encontrado - PULADO")
    else:
        ancora = next((k for k in range(ini, fim)
                       if "col_a, col_b, col_c = st.columns(" in linhas[k]), None)
        if ancora is None:
            print("1. controle_baixa        bloco de botoes nao encontrado - PULADO")
        else:
            pos = ancora
            if pos - 1 > ini and linhas[pos - 1].strip() == "st.divider()":
                pos -= 1
            alteracoes.append((pos, [
                "    st.divider()",
                "    from registro import controle_baixa",
                "",
                "    controle_baixa(remessa, row)",
                "",
            ], "controle de baixa em _detalhe"))

# 2. painel ao vivo em _tela_consulta
if "painel_ao_vivo(" in orig:
    print("2. painel_ao_vivo        ja presente - pulado")
else:
    ini, fim = faixa("_tela_consulta")
    if ini is None:
        print("2. painel_ao_vivo        _tela_consulta nao encontrado - PULADO")
    else:
        pos = ini + 1
        if pos < fim and linhas[pos].strip().startswith('"""'):
            if linhas[pos].strip().count('"""') >= 2:
                pos += 1
            else:
                pos += 1
                while pos < fim and '"""' not in linhas[pos]:
                    pos += 1
                pos += 1
        alteracoes.append((pos, [
            "",
            "    from registro import painel_ao_vivo",
            "",
            "    painel_ao_vivo()",
        ], "painel ao vivo em _tela_consulta"))

if not alteracoes:
    print()
    print("Nada a inserir. O main.py ja esta ligado.")
    raise SystemExit(0)

novas = list(linhas)
for pos, bloco, _ in sorted(alteracoes, key=lambda t: t[0], reverse=True):
    novas[pos:pos] = bloco
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("O QUE MUDA")
print("=" * 74)
for pos, bloco, onde in sorted(alteracoes, key=lambda t: t[0]):
    print()
    print("  %s  (linha %d)" % (onde, pos + 1))
    for b in bloco:
        print("  + %s" % b)

print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

try:
    compile(novo, "main.py", "exec")
    print("  sintaxe: ok")
except SyntaxError as e:
    print("  sintaxe: ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO: o resultado nao compila")

if not APLICAR:
    print()
    print("Nada gravado. Para aplicar:")
    print("  python instalar_painel.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_painel_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
