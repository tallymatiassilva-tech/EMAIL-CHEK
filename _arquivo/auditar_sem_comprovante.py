"""Auditoria das 755 remessas sem comprovante do cliente.

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

POR QUE 755 PODE SER NORMAL
    O comprovante do cliente so existe depois que ele paga a Jadlog.
    Remessa AGUARDANDO nao tem arquivo porque o pagamento nao aconteceu,
    e isso nao e falha de vinculo. O que seria falha:
      a) remessa com comprovante JADLOG e sem o do cliente, porque a
         Jadlog recebeu e o cliente pagou;
      b) PDF de comprovante no disco que nao aparece em nenhuma coluna do
         banco, arquivo existe mas o vinculo nao.

    Este script mede os dois casos e separa, entre as 755, o que e estado
    normal do que e erro de importacao.
"""
import os
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

COLUNAS = ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente")
IGNORAR = {".venv", "venv", "__pycache__", ".git", "node_modules",
           "exportacoes", ".idea", ".vscode"}


def tem(r, col):
    return bool((r.get(col) or "").strip())


with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, status, data_importacao, "
        "data_vencimento, valor_guia, caminho_guia, caminho_comp_jadlog, "
        "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]

sem = [r for r in regs if not tem(r, "caminho_comp_cliente")]
com = [r for r in regs if tem(r, "caminho_comp_cliente")]

print("=" * 78)
print("1. PANORAMA")
print("=" * 78)
print("  total de remessas       : %d" % len(regs))
print("  com comprovante cliente : %d" % len(com))
print("  sem comprovante cliente : %d  (%.0f%%)"
      % (len(sem), 100.0 * len(sem) / len(regs) if regs else 0))

print()
print("=" * 78)
print("2. AS %d SEM COMPROVANTE, POR STATUS" % len(sem))
print("=" * 78)
st_sem = Counter(r.get("status") or "(vazio)" for r in sem)
for k, v in st_sem.most_common():
    print("  %-24s %4d" % (k, v))

print()
print("  para comparar, status das %d COM comprovante" % len(com))
st_com = Counter(r.get("status") or "(vazio)" for r in com)
for k, v in st_com.most_common():
    print("  %-24s %4d" % (k, v))

print()
print("=" * 78)
print("3. O QUE AS %d JA TEM" % len(sem))
print("=" * 78)
grupos = Counter((tem(r, "caminho_guia"), tem(r, "caminho_comp_jadlog"))
                 for r in sem)
rotulo = {(True, True): "guia + comprovante jadlog",
          (True, False): "so a guia",
          (False, True): "so o comprovante jadlog",
          (False, False): "nenhum documento"}
for k in ((True, True), (True, False), (False, True), (False, False)):
    print("  %-30s %4d" % (rotulo[k], grupos.get(k, 0)))

suspeitas = [r for r in sem if tem(r, "caminho_comp_jadlog")]
print()
print("=" * 78)
print("4. SUSPEITAS: TEM COMPROVANTE JADLOG, FALTA O DO CLIENTE (%d)"
      % len(suspeitas))
print("=" * 78)

if not suspeitas:
    print("  nenhuma. Todas as que nao tem comprovante do cliente tambem")
    print("  nao tem o da Jadlog, o que indica pagamento ainda pendente.")
else:
    print("  %-18s %-22s %-12s %s"
          % ("remessa", "status", "vencimento", "cliente"))
    for r in suspeitas[:25]:
        print("  %-18s %-22s %-12s %s"
              % (r["numero_remessa"], (r.get("status") or "-")[:22],
                 (r.get("data_vencimento") or "-"),
                 (r.get("cliente") or "-")[:26]))
    if len(suspeitas) > 25:
        print("  ... e %d outras" % (len(suspeitas) - 25))
    print()
    print("  status dessas %d:" % len(suspeitas))
    for k, v in Counter(r.get("status") or "(vazio)"
                        for r in suspeitas).most_common():
        print("    %-22s %4d" % (k, v))

print()
print("=" * 78)
print("5. ARQUIVOS NO DISCO x VINCULOS NO BANCO")
print("=" * 78)

caminhos = [c for r in regs for c in
            ((r.get("caminho_guia") or "").strip(),
             (r.get("caminho_comp_jadlog") or "").strip(),
             (r.get("caminho_comp_cliente") or "").strip()) if c]

orfaos, casadas, raiz = [], [], None

if not caminhos:
    print("  nenhum caminho gravado no banco.")
else:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(p) for p in caminhos]))
        if raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        raiz = Path(".")

    print("  raiz derivada dos caminhos do banco:")
    print("    %s" % raiz)

    pdfs = []
    if raiz.is_dir():
        for p in raiz.rglob("*.pdf"):
            if not any(parte in IGNORAR for parte in p.parts):
                pdfs.append(p)

    referenciados = {Path(p).name.lower() for p in caminhos}
    orfaos = [p for p in pdfs if p.name.lower() not in referenciados]

    print("  PDFs encontrados na arvore      : %d" % len(pdfs))
    print("  nomes citados no banco          : %d" % len(referenciados))
    print("  PDFs sem nenhum vinculo         : %d" % len(orfaos))

    faltando = [p for p in caminhos if not Path(p).is_file()]
    print("  caminhos do banco sem arquivo   : %d" % len(faltando))

    if orfaos:
        print()
        print("  PDFs SEM VINCULO, POR PASTA")
        for k, v in Counter(p.parent.name for p in orfaos).most_common(15):
            print("    %-42s %4d" % (k[:42] or "(raiz)", v))

        remessas = {r["numero_remessa"] for r in regs}
        for p in orfaos:
            for parte in p.parts:
                if parte in remessas:
                    casadas.append((parte, p))
                    break

        print()
        print("  desses, %d estao em pasta com nome de remessa existente"
              % len(casadas))
        for rem, p in casadas[:15]:
            print("    %-18s %s" % (rem, p.name))

print()
print("=" * 78)
print("6. LEITURA")
print("=" * 78)

nenhum = grupos.get((False, False), 0)
print("  %d das %d nao tem nenhum documento, ou seja, o pagamento ainda"
      % (nenhum, len(sem)))
print("  nao aconteceu. Estado normal, nao falha de sistema.")

if suspeitas:
    print()
    print("  %d tem comprovante Jadlog e nao tem o do cliente. Aqui a" % len(suspeitas))
    print("  Jadlog recebeu, entao o arquivo do cliente deveria existir.")
    print("  E o grupo que merece conferencia manual ou reimportacao.")
else:
    print()
    print("  Nenhuma remessa tem comprovante Jadlog sem o do cliente.")

if orfaos:
    print()
    print("  %d PDF(s) no disco nao aparecem em nenhuma coluna do banco."
          % len(orfaos))
    if casadas:
        print("  Desses, %d estao em pasta de remessa existente: o import" % len(casadas))
        print("  nao vinculou o arquivo. E o achado mais acionavel.")
    else:
        print("  Nenhum esta em pasta de remessa: provavelmente sobra de")
        print("  importacao antiga ou arquivo de outra finalidade.")
else:
    print()
    print("  Todos os PDFs do disco estao referenciados em alguma coluna.")

print()
print("fim. nada foi alterado.")
