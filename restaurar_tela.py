"""Devolve _tela_consulta ao layout original.

DIAGNOSTICO
  painel_ao_vivo() e tela_planilha() foram inseridos no INICIO de
  _tela_consulta. Eles desenham antes do conteudo original e a tela
  parece outra.

O QUE FAZ
  1. Remove os dois blocos de onde estao (com imports e divisores).
  2. Reinsere no FIM da funcao, cada um em expander RECOLHIDO.
  3. Nao altera nenhuma outra linha.

NAO TOCA
  _detalhe, _form_campos, pipeline, banco, visualizador, telas/.

USO
  python restaurar_tela.py            # mostra antes e depois
  python restaurar_tela.py --aplicar  # grava, com backup datado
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

def azulejar(c="="):
    print(c * 74)

def faixa(nome):
    ini = next((k for k, l in enumerate(linhas)
                if l.startswith("def %s(" % nome)), None)
    if ini is None:
        return None, None
    fim = len(linhas)
    for k in range(ini + 1, len(linhas)):
        if re.match(r"^def \w+\(", linhas[k]):
            fim = k
            break
    return ini, fim

ini, fim = faixa("_tela_consulta")
if ini is None:
    sys.exit("_tela_consulta nao encontrado no main.py")

print()
azulejar()
print("1. _tela_consulta HOJE  (linhas %d-%d, %d linhas)" % (ini + 1, fim, fim - ini))
azulejar()
for k in range(ini, fim):
    print("%4d | %s" % (k + 1, linhas[k][:96]))

# ---------------------------------------------------------------- deteccao
PADROES = [
    re.compile(r"^\s*from\s+registro\s+import\s+painel_ao_vivo\s*$"),
    re.compile(r"^\s*from\s+ao_vivo\s+import\s+painel_ao_vivo\s*$"),
    re.compile(r"^\s*painel_ao_vivo\(\)\s*$"),
    re.compile(r"^\s*from\s+planilha_drive\s+import\s+tela_planilha\s*$"),
    re.compile(r"^\s*tela_planilha\(\)\s*$"),
]

achados = [k for k in range(ini, fim)
           if any(p.match(linhas[k]) for p in PADROES)]

if not achados:
    print()
    print("Nada a remover: os blocos nao estao em _tela_consulta.")
    raise SystemExit(0)

remover = set()
for k in achados:
    # a linha
    remover.add(k)
    # brancos acima e abaixo, sem atravessar codigo
    j = k - 1
    while j > ini and not linhas[j].strip():
        remover.add(j)
        j -= 1
    if linhas[j].strip() == "st.divider()":
        remover.add(j)
    j = k + 1
    while j < fim and not linhas[j].strip():
        remover.add(j)
        j += 1

# modulo que fornecia o painel
modulo = "registro"
m = re.search(r"from\s+(\w+)\s+import\s+painel_ao_vivo", orig)
if m:
    modulo = m.group(1)

restantes = [l for k, l in enumerate(linhas)
             if not (ini <= k < fim and k in remover)]

# recomputa faixa no novo texto
ini2 = next((k for k, l in enumerate(restantes)
             if l.startswith("def _tela_consulta(")), None)
fim2 = len(restantes)
for k in range(ini2 + 1, len(restantes)):
    if re.match(r"^def \w+\(", restantes[k]):
        fim2 = k
        break

CAUDA = [
    "",
    "    st.divider()",
    '    with st.expander("Painel ao vivo de todas as remessas", expanded=False):',
    "        from %s import painel_ao_vivo" % modulo,
    "",
    "        painel_ao_vivo()",
    "",
    "    st.divider()",
    '    with st.expander("Planilha no Google Drive", expanded=False):',
    "        from planilha_drive import tela_planilha",
    "",
    "        tela_planilha()",
]

# insere antes de um return final, se existir
pos = fim2
ultimo = max((k for k in range(ini2, fim2) if restantes[k].strip()), default=fim2)
if restantes[ultimo].strip().startswith("return"):
    pos = ultimo

novas = restantes[:pos] + CAUDA + restantes[pos:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
azulejar()
print("2. _tela_consulta DEPOIS")
azulejar()
ini3 = next((k for k, l in enumerate(novas)
             if l.startswith("def _tela_consulta(")), None)
fim3 = len(novas)
for k in range(ini3 + 1, len(novas)):
    if re.match(r"^def \w+\(", novas[k]):
        fim3 = k
        break
for k in range(ini3, fim3):
    marca = ">>" if k - ini3 >= pos - ini2 else "  "
    print("%s %4d | %s" % (marca, k + 1, novas[k][:88]))

print()
print("  removidas : %d linha(s)" % len(remover))
print("  inseridas : %d linha(s) no fim" % len(CAUDA))
print("  painel de : %s" % modulo)
print("  linhas    : %d -> %d" % (len(linhas), len(novas)))

try:
    compile(novo, "main.py", "exec")
    print("  sintaxe   : ok")
except SyntaxError as e:
    print("  sintaxe   : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO: o resultado nao compila")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python restaurar_tela.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_original_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
