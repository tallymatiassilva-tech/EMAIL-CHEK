"""Audita chaves de widget do Streamlit e corrige colisao entre remessas.

O PROBLEMA
    key=f"campo_{campo}" e identica para todas as remessas. O Streamlit
    guarda o valor do widget em session_state POR KEY. Entao:
      1. abre a remessa A, digita 151,20 no valor
      2. volta sem salvar
      3. abre a remessa B -> o campo vem preenchido com 151,20 da A
      4. clica em "Salvar correcao" -> grava valor errado na B
    O teste de fumaca nao pega isso: nenhum import quebra. O erro so
    aparece quando duas remessas sao abertas na mesma sessao.

O QUE FAZ
    1. acha os arquivos que usam streamlit
    2. lista TODA chave de widget e classifica em SEGURA ou SUSPEITA
       - SEGURA   : a chave varia por remessa ({remessa}, {numero}, {r[...])
       - SUSPEITA : chave constante, ou sem a remessa
    3. confere se a variavel 'remessa' existe na funcao onde a chave esta
    4. propoe a troca de campo_{campo} por campo_{remessa}_{campo}
    5. --aplicar: backup, grava, compila e confere que nao sobrou chave nua

DRY-RUN POR PADRAO.

USO
    python patch_chave_widget.py
    python patch_chave_widget.py --aplicar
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
BACKUP = Path("_backups")
MARCA = "# === PATCH CHAVE WIDGET (adapta) ==="

CHAVE = re.compile(r"""key\s*=\s*f?(["'])(.*?)\1""")
NUA = re.compile(r"^campo_\{(\w+)\}$")
VARIA = re.compile(r"\{(remessa|numero_remessa|num_remessa|r\[|detalhe\[)")
DEF = re.compile(r"^(\s*)def\s+(\w+)\s*\(")


def arquivos_streamlit():
    achados = []
    for p in sorted(Path(".").glob("*.py")):
        try:
            t = p.read_text(encoding="utf-8-sig", errors="ignore")
        except Exception:
            continue
        if "import streamlit" in t or "streamlit as st" in t:
            achados.append(p)
    return achados


def funcao_da_linha(linhas, idx):
    """(nome, inicio, indentacao) da funcao que contem a linha idx."""
    for i in range(idx, -1, -1):
        m = DEF.match(linhas[i])
        if m:
            return m.group(2), i, len(m.group(1))
    return None, None, None


def remessa_no_escopo(linhas, inicio, idx):
    """'remessa' aparece como variavel entre o def e a linha da chave?"""
    trecho = "\n".join(linhas[inicio:idx])
    if re.search(r"(?m)^\s*remessa\s*=", trecho):
        return True
    if re.search(r"def\s+\w+\s*\([^)]*\bremessa\b", trecho):
        return True
    return False


print("=" * 78)
print("1. CHAVES DE WIDGET NOS ARQUIVOS STREAMLIT")
print("=" * 78)

alvos = arquivos_streamlit()
if not alvos:
    raise SystemExit("nenhum arquivo com streamlit encontrado nesta pasta.")

print("  arquivos: %s" % ", ".join(p.name for p in alvos))

seguras = []
suspeitas = []
fixaveis = []

for p in alvos:
    texto = p.read_text(encoding="utf-8-sig", errors="ignore")
    if MARCA in texto:
        print("  %s: patch ja aplicado, pulando" % p.name)
        continue
    linhas = texto.splitlines()
    for i, linha in enumerate(linhas):
        for m in CHAVE.finditer(linha):
            conteudo = m.group(2)
            if VARIA.search(conteudo):
                seguras.append((p.name, i + 1, conteudo))
                continue
            nome_fn, inicio, _ = funcao_da_linha(linhas, i)
            tem_remessa = (
                remessa_no_escopo(linhas, inicio, i) if inicio is not None else False
            )
            suspeitas.append((p.name, i + 1, conteudo, nome_fn, tem_remessa))
            if NUA.match(conteudo) and tem_remessa:
                fixaveis.append((p.name, i + 1, conteudo, nome_fn))

print()
print("  chaves SEGURAS (variam por remessa): %d" % len(seguras))
print("  chaves SUSPEITAS                   : %d" % len(suspeitas))
print()

if suspeitas:
    print("  %-22s %-6s %-30s %-24s %s"
          % ("arquivo", "linha", "chave", "funcao", "remessa no escopo"))
    for arq, ln, cont, fn, tem in suspeitas:
        print("  %-22s %-6d %-30s %-24s %s"
              % (arq, ln, cont[:30], (fn or "?")[:24],
                 "SIM" if tem else "nao"))

print()
print("=" * 78)
print("2. O QUE PODE SER CORRIGIDO AUTOMATICAMENTE")
print("=" * 78)
print("  candidatas: %d" % len(fixaveis))
for arq, ln, cont, fn in fixaveis:
    m = NUA.match(cont)
    var = m.group(1)
    print("  %-22s linha %-5d %s -> campo_{remessa}_%s  (em %s)"
          % (arq, ln, cont, "{%s}" % var, fn))

nao_fixaveis = [s for s in suspeitas
                if not (NUA.match(s[2]) and s[4])]
if nao_fixaveis:
    print()
    print("  fora do padrao reconhecido (revisar a mao): %d" % len(nao_fixaveis))
    for arq, ln, cont, fn, tem in nao_fixaveis:
        motivo = ("sem 'remessa' na funcao" if not tem
                  else "formato da chave diferente de campo_{campo}")
        print("  %-22s linha %-5d %-28s %s" % (arq, ln, cont[:28], motivo))

if not APLICAR:
    print()
    print("  DRY-RUN. Nada foi gravado.")
    print("  aplicar: python patch_chave_widget.py --aplicar")
    raise SystemExit(0)

if not fixaveis:
    print()
    print("  Nada fixavel. Nada gravado.")
    raise SystemExit(1)

# ---------------------------------------------------------------- aplicar
print()
print("=" * 78)
print("3. APLICANDO")
print("=" * 78)

por_arquivo = {}
for arq, ln, cont, fn in fixaveis:
    por_arquivo.setdefault(arq, []).append((ln, cont))

pasta = BACKUP / datetime.now().strftime("%Y%m%d_%H%M%S")
pasta.mkdir(parents=True, exist_ok=True)

for arq, itens in por_arquivo.items():
    p = Path(arq)
    bruto = p.read_bytes()
    tinha_bom = bruto.startswith(b"\xef\xbb\xbf")
    texto = bruto.decode("utf-8-sig")
    novo = texto

    for ln, cont in itens:
        m = NUA.match(cont)
        var = m.group(1)
        # troca apenas a string literal, preservando quote e prefixo f
        antigo = 'f"campo_%s"' % ("{%s}" % var)
        novo_literal = 'f"campo_{remessa}_%s"' % ("{%s}" % var)
        if antigo not in novo:
            antigo = "f'campo_%s'" % ("{%s}" % var)
            novo_literal = "f'campo_{remessa}_%s'" % ("{%s}" % var)
        if antigo not in novo:
            print("  %s linha %d: literal nao encontrado, pulando" % (arq, ln))
            continue
        novo = novo.replace(antigo, novo_literal, 1)

    if novo == texto:
        print("  %s: nenhuma alteracao efetiva, pulando" % arq)
        continue

    try:
        compile(novo, arq, "exec")
    except SyntaxError as e:
        print("  %s: proposta invalida (linha %s: %s), pulando"
              % (arq, e.lineno, e.msg))
        continue

    bk = pasta / p.name
    shutil.copy2(p, bk)
    if not bk.is_file() or bk.stat().st_size != p.stat().st_size:
        print("  %s: backup nao conferiu, pulando" % arq)
        continue

    p.write_bytes((b"\xef\xbb\xbf" if tinha_bom else b"")
                  + novo.encode("utf-8"))
    print("  %s: %d chave(s) corrigida(s) | backup %s"
          % (arq, len(itens), bk.name))

# ---------------------------------------------------------------- conferir
print()
print("=" * 78)
print("4. CONFERENCIA POS-APLICACAO")
print("=" * 78)

restou = 0
for p in arquivos_streamlit():
    texto = p.read_text(encoding="utf-8-sig", errors="ignore")
    for m in CHAVE.finditer(texto):
        if NUA.match(m.group(2)) and not VARIA.search(m.group(2)):
            restou += 1
            print("  AINDA NU: %s -> %s" % (p.name, m.group(2)))
print("  chaves nuas restantes: %d" % restou)
print()
print("  rollback, se necessario:")
for arq in por_arquivo:
    print('    copy "%s" "%s"'
          % ((pasta / Path(arq).name).resolve(), Path(arq).resolve()))
print()
print("fim.")
