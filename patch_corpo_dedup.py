"""Corrige _extrair_imagens_do_corpo para deduplicar por sha256.

O DEFEITO
    A funcao recebe 'hashes' e nunca usa: nenhum sha256, nenhuma
    comparacao. Grava sempre com _nome_livre. A mesma imagem do corpo
    vira corpo_imagem_01.png numa coleta e corpo_imagem_01_1.png na
    seguinte, com bytes identicos.

A CORRECAO
    Calcula o hash do bytes decodificado, consulta 'hashes' antes de
    gravar e registra a chave quando grava.

    Quando o conteudo ja existe, devolve o caminho existente em vez de
    criar copia. Isso e proposital: _salvar_anexos usa a lista devolvida
    para saber se a mensagem tinha documento. Se a duplicata sumisse da
    lista, um e-mail cujo conteudo todo ja estava no disco pareceria
    vazio.

DRY-RUN POR PADRAO. --aplicar grava, com backup e teste ao final.
"""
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
ALVO = Path("outlook_reader.py")
FUNCAO = "def _extrair_imagens_do_corpo"
MARCA_INI = 'sufixo = EXT_POR_MIME.get("image/" + formato'
MARCA_FIM = 'log.warning("Falha ao gravar %s: %s", alvo.name, e)'

if not ALVO.is_file():
    raise SystemExit("outlook_reader.py nao encontrado nesta pasta")

bruto_arq = ALVO.read_bytes()
tinha_bom = bruto_arq.startswith(b"\xef\xbb\xbf")
texto = bruto_arq.decode("utf-8-sig")
linhas = texto.splitlines()

if "hashes[chave] = alvo.name" in texto:
    raise SystemExit("patch ja aplicado: 'hashes[chave] = alvo.name' ja existe")

i_fn = next((i for i, l in enumerate(linhas) if l.startswith(FUNCAO)), None)
i_ini = next((i for i, l in enumerate(linhas) if MARCA_INI in l), None)
i_fim = next((i for i, l in enumerate(linhas) if MARCA_FIM in l), None)

if i_fn is None:
    raise SystemExit("funcao _extrair_imagens_do_corpo nao encontrada")
if i_ini is None or i_fim is None:
    raise SystemExit("bloco de gravacao da imagem nao encontrado")
if not (i_fn < i_ini < i_fim):
    raise SystemExit("bloco encontrado fora da funcao. abortando")

indent = linhas[i_ini][: len(linhas[i_ini]) - len(linhas[i_ini].lstrip())]


def L(nivel, txt):
    return indent + "    " * nivel + txt


bloco = [
    L(0, 'sufixo = EXT_POR_MIME.get("image/" + formato, "." + formato)'),
    L(0, "chave = hashlib.sha256(bruto).hexdigest()"),
    L(0, "ja = hashes.get(chave)"),
    L(0, "if ja:"),
    L(1, "salvos.append(destino / ja)"),
    L(1, "continue"),
    L(0, 'alvo = _nome_livre(destino / ("corpo_imagem_%02d%s" % (n, sufixo)))'),
    L(0, "try:"),
    L(1, "alvo.write_bytes(bruto)"),
    L(1, "salvos.append(alvo)"),
    L(1, "hashes[chave] = alvo.name"),
    L(0, "except OSError as e:"),
    L(1, MARCA_FIM),
]

novas = linhas[:i_ini] + bloco + linhas[i_fim + 1:]
novo_texto = "\n".join(novas) + ("\n" if texto.endswith("\n") else "")

print("=" * 76)
print("1. O QUE ESTA LA HOJE (linhas %d-%d)" % (i_ini + 1, i_fim + 1))
print("=" * 76)
for n in range(i_ini, i_fim + 1):
    print("  %4d | %s" % (n + 1, linhas[n]))

print()
print("=" * 76)
print("2. O QUE FICA NO LUGAR")
print("=" * 76)
for n, l in enumerate(bloco, i_ini + 1):
    print("  %4d | %s" % (n, l))

try:
    compile(novo_texto, "outlook_reader.py", "exec")
    print()
    print("  sintaxe: OK")
except SyntaxError as e:
    print()
    print("  SINTAXE INVALIDA na proposta (linha %s: %s). Nada sera gravado."
          % (e.lineno, e.msg))
    raise SystemExit(1)

if not APLICAR:
    print()
    print("  DRY-RUN. Nada foi gravado.")
    print("  aplicar: python patch_corpo_dedup.py --aplicar")
    raise SystemExit(0)

# ---------------------------------------------------------------- aplicar
print()
print("=" * 76)
print("3. APLICANDO")
print("=" * 76)

pasta_bk = Path("_backups")
pasta_bk.mkdir(exist_ok=True)
bk = pasta_bk / ("outlook_reader_%s.py"
                 % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(ALVO, bk)
if not bk.is_file() or bk.stat().st_size != ALVO.stat().st_size:
    raise SystemExit("backup nao conferiu. nada foi alterado.")
print("  backup: %s (%d bytes)" % (bk.name, bk.stat().st_size))

ALVO.write_bytes((b"\xef\xbb\xbf" if tinha_bom else b"") + novo_texto.encode("utf-8"))
depois = ALVO.read_text(encoding="utf-8-sig")

print("  gravado: %d linhas (antes %d)" % (len(depois.splitlines()), len(linhas)))

# ---------------------------------------------------------------- conferir
print()
print("=" * 76)
print("4. CONFERENCIA")
print("=" * 76)

checks = [
    ("hash calculado", "chave = hashlib.sha256(bruto).hexdigest()" in depois),
    ("consulta antes de gravar", "ja = hashes.get(chave)" in depois),
    ("registra a chave", "hashes[chave] = alvo.name" in depois),
    ("uma unica escrita", depois.count("alvo.write_bytes") == 1),
    ("hashlib importado", "import hashlib" in depois),
]
for nome, ok in checks:
    print("  %-28s %s" % (nome, "OK" if ok else "FALHOU"))

if not all(ok for _, ok in checks):
    print()
    print("  Restaurando backup por seguranca.")
    shutil.copy2(bk, ALVO)
    print("  restaurado: outlook_reader.py")
    raise SystemExit(1)

# ---------------------------------------------------------------- teste vivo
print()
print("=" * 76)
print("5. TESTE COM A FUNCAO REAL")
print("=" * 76)

import base64
import importlib
import os
import tempfile

import outlook_reader as o
importlib.reload(o)

padrao = getattr(o, "RE_IMAGEM_CORPO", None)
if padrao is None:
    print("  RE_IMAGEM_CORPO nao existe. Teste nao executado.")
    raise SystemExit(0)

print("  regex: %s" % padrao.pattern[:76])

payload = base64.b64encode(os.urandom(3000)).decode()
html = '<html><body><img src="data:image/png;base64,%s"></body></html>' % payload


class Msg:
    HTMLBody = html


base = Path(tempfile.mkdtemp(prefix="corpo_"))
pasta = base / "18100000000001"
pasta.mkdir()


def nomes():
    return sorted(x.name for x in pasta.iterdir() if x.is_file())


h = {}
o._extrair_imagens_do_corpo(Msg(), pasta, h)
n1 = nomes()
o._extrair_imagens_do_corpo(Msg(), pasta, h)
n2 = nomes()
h2 = o._hashes_da_pasta(pasta)
o._extrair_imagens_do_corpo(Msg(), pasta, h2)
n3 = nomes()

print("  1a chamada          -> %s" % (n1 or "(nada)"))
print("  2a, mesmo hashes    -> %s" % (n2 or "(nada)"))
print("  3a, hashes do disco -> %s" % (n3 or "(nada)"))

print()
if not n1:
    print("  A imagem de teste nao foi extraida: o regex nao casou com o HTML")
    print("  que gerei. O patch esta aplicado, mas este teste nao valida.")
    print("  Me diga o padrao da linha acima e eu ajusto o HTML do teste.")
elif len(n1) == 1 and len(n2) == 1 and len(n3) == 1:
    print("  DEDUP OK nas tres situacoes:")
    print("    - mesma rodada reusa o arquivo")
    print("    - rodada nova reconstroi o indice do disco e reusa tambem")
else:
    print("  AINDA MULTIPLICA: %d -> %d -> %d" % (len(n1), len(n2), len(n3)))
    print("  O patch nao bastou. Restaurando backup.")
    shutil.copy2(bk, ALVO)
    print("  restaurado.")

shutil.rmtree(base, ignore_errors=True)

print()
print("fim. Nenhum arquivo do projeto foi apagado.")
print("rollback:")
print('    copy "%s" "outlook_reader.py"' % bk.resolve())
