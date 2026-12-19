"""Acrescenta as colunas de baixa ao export_excel.py, com verificacao.

POR QUE
  export_excel.py monta as colunas por uma lista fixa COLUNAS (linha 82)
  que nao tem baixa_em, baixa_protocolo nem baixa_obs. O .xlsx sai sem a
  baixa, mesmo depois de voce dar baixa na tela.

CONDICAO PARA ALTERAR
  _linhas_para_excel() precisa percorrer COLUNAS. Se ela montar a linha
  campo a campo, acrescentar na lista nao resolve, e o script recusa e
  mostra o corpo da funcao para eu ajustar.

USO
  python adicionar_baixa_excel.py            # mostra, nao grava
  python adicionar_baixa_excel.py --aplicar  # grava, com backup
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
    ("baixa_em", "Data da baixa"),
    ("baixa_protocolo", "Protocolo da baixa"),
    ("baixa_obs", "Observacao da baixa"),
]

if not ALVO.is_file():
    sys.exit("export_excel.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arvore = ast.parse(orig)


def linha(c="="):
    print(c * 74)


def acha(nome, tipo):
    for n in arvore.body:
        if isinstance(n, tipo):
            alvos = getattr(n, "targets", [])
            if any(getattr(t, "id", "") == nome for t in alvos):
                return n
    return None


print()
linha()
print("1. COLUNAS")
linha()
no_col = acha("COLUNAS", ast.Assign)
if no_col is None or not isinstance(no_col.value, ast.List):
    sys.exit("COLUNAS nao e uma lista literal. Cole o trecho da linha 82.")

itens = no_col.value.elts
formato = "str"
if itens and isinstance(itens[0], (ast.Tuple, ast.List)):
    formato = "par"
print("  linha %d | %d itens | formato %s" % (no_col.lineno, len(itens), formato))
for e in itens:
    if isinstance(e, ast.Constant):
        print("     %r" % (e.value,))
    elif isinstance(e, (ast.Tuple, ast.List)):
        print("     (%s)" % ", ".join(repr(getattr(x, "value", "?")) for x in e.elts))

# ja tem?
texto_col = ast.get_source_segment(orig, no_col.value) or ""
faltando = [c for c, _ in NOVAS if c not in texto_col]
print()
print("  faltando: %s" % (", ".join(faltando) or "nenhuma"))

print()
linha()
print("2. _linhas_para_excel PERCORRE COLUNAS?")
linha()
no_fn = next((n for n in arvore.body
              if isinstance(n, ast.FunctionDef) and n.name == "_linhas_para_excel"), None)
if no_fn is None:
    sys.exit("_linhas_para_excel nao encontrada")
corpo = ast.get_source_segment(orig, no_fn) or ""
usa = "COLUNAS" in corpo
print("  linha %d | percorre COLUNAS: %s" % (no_fn.lineno, "SIM" if usa else "NAO"))
for l in corpo.splitlines()[:14]:
    print("     | %s" % l[:86])
if not usa:
    print()
    print("  A funcao monta a linha campo a campo. Acrescentar em COLUNAS")
    print("  nao bastaria. Cole esta saida e eu monto o patch exato.")
    raise SystemExit(0)

print()
linha()
print("3. MAPA DE CABECALHO")
linha()
mapa = None
for n in arvore.body:
    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict):
        chaves = [getattr(k, "value", None) for k in n.value.keys]
        if chaves and any(isinstance(c, str) and c in
                          ("valor_guia", "numero_remessa", "status") for c in chaves):
            mapa = n
            break
if mapa is None:
    print("  nenhum dicionario de rotulos no nivel do modulo")
    print("  O cabecalho deve ser montado dentro de _escrever_cabecalho.")
    print("  Cole esta saida e eu ajusto o patch.")
    raise SystemExit(0)
nome_mapa = mapa.targets[0].id
print("  %s na linha %d | %d entradas" % (nome_mapa, mapa.lineno, len(mapa.value.keys)))
for k, v in list(zip(mapa.value.keys, mapa.value.values))[:6]:
    print("     %-24r -> %r" % (getattr(k, "value", "?"), getattr(v, "value", "?")))

if not faltando:
    print()
    print("Nada a fazer: as colunas ja estao no export.")
    raise SystemExit(0)

# ------------------------------------------------------------------ montagem
novas = list(linhas)

def inserir_antes_da_linha(indice, texto_novo):
    novas.insert(indice, texto_novo)

# mapa de cabecalho: insere antes do fechamento }
fim_mapa = mapa.end_lineno - 1
ind_mapa = re.match(r"^(\s*)", linhas[fim_mapa - 1]).group(1)
adj = []
for campo, rotulo in NOVAS:
    if campo in faltando:
        adj.append('%s"%s": "%s",' % (ind_mapa, campo, rotulo))
novas[fim_mapa:fim_mapa] = adj

# COLUNAS: insere antes do fechamento ]
fim_col = no_col.end_lineno - 1
ind_col = re.match(r"^(\s*)", linhas[fim_col - 1]).group(1)
adj_col = []
for campo, _ in NOVAS:
    if campo not in faltando:
        continue
    adj_col.append(("%s(%r, %r)," % (ind_col, campo, dict(NOVAS)[campo]))
                   if formato == "par" else "%s%r," % (ind_col, campo))
novas[fim_col:fim_col] = adj_col

novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
linha()
print("4. DEPOIS")
linha()
for k, l in enumerate(novas):
    if "baixa_em" in l or "baixa_protocolo" in l or "baixa_obs" in l:
        print("%4d | %s" % (k + 1, l[:86]))

print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

try:
    ast.parse(novo)
    print("  sintaxe: ok")
except SyntaxError as e:
    print("  sintaxe: ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python adicionar_baixa_excel.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_baixa_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
