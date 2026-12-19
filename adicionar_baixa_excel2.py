"""Acrescenta as colunas de baixa ao export_excel.py.

O QUE JA SE SABE
  COLUNAS = lista de tuplas (campo, rotulo, largura), 31 itens.
  _linhas_para_excel() percorre COLUNAS -> os valores entram sozinhos.
  O cabecalho nao usa dicionario de modulo: e montado dentro de
  _escrever_cabecalho().

O QUE ESTE SCRIPT FAZ
  1. imprime _escrever_cabecalho() e _valor_celula() por inteiro;
  2. confere se o cabecalho percorre COLUNAS;
  3. acrescenta as tres tuplas de baixa antes do ] da lista;
  4. valida a sintaxe e so grava com --aplicar.

USO
  python adicionar_baixa_excel2.py            # mostra
  python adicionar_baixa_excel2.py --aplicar  # grava, com backup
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
ALVO = Path("export_excel.py")
NOVAS = [
    ("baixa_em", "Baixa em", 12),
    ("baixa_protocolo", "Protocolo Baixa", 18),
    ("baixa_obs", "Observacao Baixa", 30),
]

if not ALVO.is_file():
    sys.exit("export_excel.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arvore = ast.parse(orig)


def linha(c="="):
    print(c * 74)


def fonte(nome):
    for n in arvore.body:
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            seg = ast.get_source_segment(orig, n) or ""
            return n.lineno, n.end_lineno, seg
    return None, None, None


for nome in ("_escrever_cabecalho", "_valor_celula"):
    i, f, seg = fonte(nome)
    print()
    linha()
    print("%s()  linha %s-%s" % (nome, i, f))
    linha()
    if seg is None:
        print("  nao encontrada")
        continue
    for l in seg.splitlines():
        print("  | %s" % l[:92])

i_cab, _, seg_cab = fonte("_escrever_cabecalho")
cab_usa = seg_cab is not None and "COLUNAS" in seg_cab

# ---------------------------------------------------------------- colunas
no = next((n for n in arvore.body
           if isinstance(n, ast.Assign)
           and getattr(n.targets[0], "id", "") == "COLUNAS"), None)
if no is None:
    sys.exit("COLUNAS nao encontrado")

print()
linha()
print("DIAGNOSTICO")
linha()
print("  cabecalho percorre COLUNAS : %s" % ("SIM" if cab_usa else "NAO"))
print("  itens em COLUNAS           : %d" % len(no.value.elts))

texto_col = ast.get_source_segment(orig, no.value) or ""
faltando = [c for c, _, _ in NOVAS if c not in texto_col]
print("  faltando                   : %s" % (", ".join(faltando) or "nenhuma"))

if not faltando:
    print()
    print("Nada a fazer: as colunas ja estao em COLUNAS.")
    raise SystemExit(0)

if not cab_usa:
    print()
    print("  ATENCAO: o cabecalho NAO percorre COLUNAS. Acrescentar so na")
    print("  lista faria os valores aparecerem com o rotulo errado ou sem")
    print("  largura. O cabecalho e montado a mao e o patch precisa incluir")
    print("  os tres rotulos. Cole a saida acima e eu monto o ponto exato.")

# ---------------------------------------------------------------- montagem
fim = no.end_lineno - 1          # linha do ]
ind = re.match(r"^(\s*)", linhas[fim - 1]).group(1)
novas = []
for campo, rotulo, largura in NOVAS:
    if campo in faltando:
        novas.append('%s(%r, %r, %d),' % (ind, campo, rotulo, largura))

saida = list(linhas)
saida[fim:fim] = novas
novo = "\n".join(saida) + ("\n" if orig.endswith("\n") else "")

print()
linha()
print("DEPOIS")
linha()
for k in range(max(0, fim - 3), min(len(saida), fim + len(novas) + 2)):
    print("%4d | %s" % (k + 1, saida[k][:88]))
print()
print("  itens em COLUNAS: %d -> %d" % (len(no.value.elts), len(no.value.elts) + len(novas)))

try:
    ast.parse(novo)
    print("  sintaxe: ok")
except SyntaxError as e:
    print("  sintaxe: ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python adicionar_baixa_excel2.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_baixacol_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
