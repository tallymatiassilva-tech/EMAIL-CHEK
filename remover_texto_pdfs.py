"""Remove a chamada _texto_pdfs(remessa) do _detalhe. v10

MOTIVO
  O texto do PDF agora aparece na aba "Texto do arquivo", dentro de
  cada documento. A secao "Texto dos PDFs" no rodape lia o mesmo
  arquivo de novo e ficou redundante.

O QUE FAZ
  1. Remove a linha "_texto_pdfs(remessa)" dentro de _detalhe.
  2. Remove o st.divider() imediatamente acima, para nao deixar
     divisor solto no fim da pagina.
  3. NAO remove a def _texto_pdfs, que fica disponivel caso precise.

NAO TOCA
  Documentos, formulario, botoes, pipeline, banco, visualizador.

IDEMPOTENTE
  Se a chamada ja nao existe, nao faz nada.

USO
  python remover_texto_pdfs.py            # aplica
  python remover_texto_pdfs.py --dry-run  # so mostra
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

DRY = "--dry-run" in sys.argv
ALVO = Path("main.py")
if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

ini = next((k for k, l in enumerate(linhas) if l.startswith("def _detalhe(")), None)
if ini is None:
    sys.exit("def _detalhe nao encontrado")

fim = len(linhas)
for k in range(ini + 1, len(linhas)):
    if re.match(r"^def \w+\(", linhas[k]):
        fim = k
        break

chamada = next((k for k in range(ini, fim)
                if re.match(r"^\s+_texto_pdfs\(remessa\)\s*$", linhas[k])), None)

print("=" * 74)
print("1. CHAMADAS DE _texto_pdfs NO ARQUIVO")
print("=" * 74)
todas = [k for k, l in enumerate(linhas) if "_texto_pdfs(" in l]
for k in todas:
    tipo = "def" if linhas[k].strip().startswith("def ") else "chamada"
    print("  %4d | %-8s | %s" % (k + 1, tipo, linhas[k].strip()[:60]))

print()
print("=" * 74)
print("2. FIM DO _detalhe ANTES")
print("=" * 74)
for k in range(max(ini, fim - 14), fim):
    marca = ">>" if k == chamada else "  "
    print("%s %4d | %s" % (marca, k + 1, linhas[k][:80]))

if chamada is None:
    print()
    print("  A chamada ja nao existe em _detalhe. Nada a remover.")
    raise SystemExit(0)

remover = [chamada]
if chamada > ini and linhas[chamada - 1].strip() == "st.divider()":
    remover.insert(0, chamada - 1)
while chamada + 1 < len(linhas) and not linhas[chamada + 1].strip() \
        and (chamada + 1) not in remover:
    remover.append(chamada + 1)
    break

novas = [l for i, l in enumerate(linhas) if i not in remover]

# nao deixar dois divisores seguidos no fim da funcao
ini2 = next((k for k, l in enumerate(novas) if l.startswith("def _detalhe(")), None)
fim2 = next((k for k in range(ini2 + 1, len(novas))
             if re.match(r"^def \w+\(", novas[k])), len(novas))
for k in range(fim2 - 1, ini2 + 1, -1):
    if not novas[k].strip():
        continue
    if novas[k].strip() == "st.divider()" and k - 1 > ini2 \
            and novas[k - 1].strip() == "st.divider()":
        del novas[k]
    break

novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("3. FIM DO _detalhe DEPOIS")
print("=" * 74)
for k in range(max(0, fim2 - 12), fim2):
    print("   %4d | %s" % (k + 1, novas[k][:80]))

print()
print("  linhas removidas: %d  (%s)" % (
    len(remover), ", ".join(str(r + 1) for r in sorted(remover))))
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

print()
print("=" * 74)
print("4. CONFERENCIA")
print("=" * 74)
print("  def _texto_pdfs ainda existe : %s"
      % ("sim" if any(l.startswith("def _texto_pdfs(") for l in novas) else "NAO"))
print("  mostrar_documentos presente  : %s"
      % ("sim" if any("mostrar_documentos(" in l for l in novas) else "NAO"))
print("  _form_campos presente        : %s"
      % ("sim" if any("_form_campos(remessa" in l for l in novas) else "NAO"))
print("  st.session_state.textos      : %s"
      % ("ainda usada no Reprocessar" if any("session_state.textos" in l for l in novas) else "nao"))

try:
    compile(novo, "main.py", "exec")
    print("  sintaxe                      : ok")
except SyntaxError as e:
    print("  sintaxe                      : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO: o resultado nao compila")

if DRY:
    print()
    print("dry-run: nada gravado.")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_semtexto_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
