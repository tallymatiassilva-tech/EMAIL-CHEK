"""Mostra como o visualizador trata o zoom. Somente leitura."""
import ast
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ALVO = Path("visualizador.py")
if not ALVO.is_file():
    sys.exit("visualizador.py nao encontrado")

txt = ALVO.read_text(encoding="utf-8-sig")
linhas = txt.splitlines()

print("=" * 74)
print("1. ARQUIVO INTEIRO (%d linhas)" % len(linhas))
print("=" * 74)
for k, l in enumerate(linhas, 1):
    print("%4d | %s" % (k, l[:92]))

print()
print("=" * 74)
print("2. DIAGNOSTICO")
print("=" * 74)

arvore = ast.parse(txt)

# assinatura
fn = None
for n in ast.walk(arvore):
    if isinstance(n, ast.FunctionDef) and n.name == "mostrar_documentos":
        fn = n
        break

if fn is None:
    sys.exit("mostrar_documentos nao encontrada")

params = [a.arg for a in fn.args.args]
defaults = [ast.literal_eval(d) if isinstance(d, ast.Constant) else "?"
            for d in fn.args.defaults]
print("  mostrar_documentos: linha %d" % fn.lineno)
print("  parametros         : %s" % ", ".join(params))
print("  defaults           : %s" % (defaults or "nenhum"))

seg = ast.get_source_segment(txt, fn) or ""
corpo = seg

print()
print("  zoom aparece no corpo       : %s" % ("SIM (%d vez(es))" % corpo.count("zoom")
                                                if "zoom" in corpo else "NAO <-- causa provavel"))

# decorators e cache
dec = [ast.get_source_segment(txt, d) or "" for d in fn.decorator_list]
print("  decorators da funcao        : %s" % (dec or "nenhum"))

caches = [(n.lineno, ast.get_source_segment(txt, n) or "")
          for n in arvore.body
          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
          and any("cache" in (ast.get_source_segment(txt, d) or "")
                  for d in n.decorator_list)]
print("  funcoes com cache           : %s" % ([c[0] for c in caches] or "nenhuma"))
for ln, s in caches:
    nome = re.match(r"(?:def|@\w+\()?\s*(?:def\s+)?(\w+)", s.strip())
    print("     linha %d: %s" % (ln, (s.splitlines() or [""])[0][:60]))

# como desenha
print()
print("  como desenha a imagem:")
for k, l in enumerate(linhas, 1):
    if re.search(r"st\.image|st\.pdf|width=|use_container_width|dpi|zoom_factor|"
                 r"scale|resize|thumbnail", l):
        print("     %4d | %s" % (k, l.strip()[:84]))

print()
print("=" * 74)
print("3. O QUE PROCURAR")
print("=" * 74)
print("  a) 'zoom aparece no corpo: NAO'")
print("     -> a funcao aceita o parametro e nao usa. O conserto e interno.")
print("  b) 'zoom aparece: SIM' + funcao com cache")
print("     -> se zoom nao estiver na chave do cache, a imagem volta igual.")
print("  c) st.image com width/largura fixa")
print("     -> a imagem e reduzida depois de renderizada; zoom precisa")
print("        entrar nesse width, nao no DPI.")
