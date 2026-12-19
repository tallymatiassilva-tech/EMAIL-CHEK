"""Move o visualizador de _texto_pdfs para _detalhe. v7

O PROBLEMA
  O bloco esta dentro de _texto_pdfs(). Se essa funcao e chamada dentro
  de expander, condicional ou so depois de botao, o documento aparece as
  vezes e some em outras - sintoma de "tela antiga voltando".

A CORRECAO
  1. Remove o bloco de _texto_pdfs.
  2. Insere em _detalhe, no nivel da funcao, depois do guard
     "if not detalhe.get('ok'): ... return".
  3. Nao mexe em mais nada.

USO
  python mover_visualizador.py             # so diagnostico
  python mover_visualizador.py --aplicar   # grava, com backup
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

original = ALVO.read_text(encoding="utf-8-sig")
linhas = original.splitlines()

print("=" * 78)
print("1. ONDE O BLOCO ESTA HOJE")
print("=" * 78)
marca = next((k for k, l in enumerate(linhas)
              if "mostrar_documentos(remessa" in l), None)
if marca is None:
    print("  bloco NAO encontrado no main.py")
else:
    fn = next((k for k in range(marca, -1, -1) if re.match(r"^def ", linhas[k])), None)
    print("  linha %d: %s" % (marca + 1, linhas[marca].strip()))
    print("  esta dentro de: %s" % (linhas[fn].strip() if fn is not None else "?"))

print()
print("=" * 78)
print("2. _detalhe INTEIRO")
print("=" * 78)
ini = next((k for k, l in enumerate(linhas) if re.match(r"^def _detalhe\(", l)), None)
if ini is None:
    sys.exit("  def _detalhe nao encontrado no main.py")
fim = next((k for k in range(ini + 1, len(linhas))
            if re.match(r"^def ", linhas[k])), len(linhas))
for k in range(ini, fim):
    print("  %4d | %s" % (k + 1, linhas[k][:96]))

tem_call = any("_texto_pdfs(remessa)" in linhas[k] for k in range(ini, fim))
print()
print("  _detalhe chama _texto_pdfs: %s" % ("SIM" if tem_call else "NAO"))

if marca is not None and ini <= marca < fim:
    print()
    print("  O bloco JA esta em _detalhe. Nada a mover.")
    raise SystemExit(0)

if not tem_call:
    print()
    print("  _detalhe nao chama _texto_pdfs. A tela exibida vem de outro")
    print("  ponto. Me mande a saida acima e eu ajusto o alvo.")
    raise SystemExit(1)

if marca is not None:
    ini_b = marca
    while ini_b > 0 and linhas[ini_b].strip() != "try:":
        ini_b -= 1
    if ini_b > 0 and linhas[ini_b - 1].strip().startswith("#"):
        ini_b -= 1
    fim_b = marca
    while fim_b < len(linhas) and "Visualizador indisponivel" not in linhas[fim_b]:
        fim_b += 1
    while fim_b + 1 < len(linhas) and not linhas[fim_b + 1].strip():
        fim_b += 1
    base = linhas[:ini_b] + linhas[fim_b + 1:]
    print()
    print("  removidas %d linha(s) de _texto_pdfs (linhas %d-%d)"
          % (fim_b - ini_b + 1, ini_b + 1, fim_b + 1))
else:
    base = linhas[:]

ini2 = next((k for k, l in enumerate(base) if re.match(r"^def _detalhe\(", l)), None)
fim2 = next((k for k in range(ini2 + 1, len(base))
             if re.match(r"^def ", base[k])), len(base))

pos = None
for k in range(ini2, fim2):
    if 'if not detalhe.get("ok")' in base[k]:
        r = next((j for j in range(k, min(k + 6, fim2))
                  if base[j].strip() == "return"), None)
        if r is not None:
            pos = r + 1
        break

if pos is None:
    pos = ini2 + 1
    if pos < len(base) and base[pos].strip().startswith('"""'):
        if base[pos].strip().count('"""') >= 2:
            pos += 1
        else:
            pos += 1
            while pos < len(base) and '"""' not in base[pos]:
                pos += 1
            pos += 1
    print()
    print("  guard 'if not detalhe.get(ok)' nao encontrado - inserindo")
    print("  logo apos a docstring de _detalhe.")

BLOCO = [
    "# Documentos originais: confere o campo contra o PDF sem sair da tela.",
    "try:",
    "    from visualizador import mostrar_documentos",
    "",
    "    mostrar_documentos(remessa, colunas=3, zoom=1.0)",
    "except Exception as _e:",
    '    st.warning("Visualizador indisponivel: %s" % _e)',
    "",
]
novo_linhas = base[:pos] + ["    " + b if b else "" for b in BLOCO] + base[pos:]
novo = "\n".join(novo_linhas)
if original.endswith("\n"):
    novo += "\n"

print()
print("=" * 78)
print("3. DEPOIS  (bloco inserido em _detalhe, linha %d)" % (pos + 1))
print("=" * 78)
for k in range(max(0, pos - 6), min(len(novo_linhas), pos + len(BLOCO) + 6)):
    marca2 = ">>" if pos <= k < pos + len(BLOCO) else "  "
    print("%s %4d | %s" % (marca2, k + 1, novo_linhas[k][:96]))

print()
print("  caracteres: %d -> %d" % (len(original), len(novo)))

if not APLICAR:
    print()
    print("Nada gravado. Para aplicar:")
    print("  python mover_visualizador.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_mover_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print()
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
