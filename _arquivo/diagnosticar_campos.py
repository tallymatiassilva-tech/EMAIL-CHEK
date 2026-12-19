"""Diagnostico dos campos Autenticacao Cliente e ID Transacao Cliente.

1. Colunas reais da tabela reembolsos que mencionam autenticacao/transacao.
2. Como export_excel.py mapeia essas colunas.
3. Texto bruto de um comprovante PIX, com numero de linha, para achar
   os rotulos reais de autenticacao e ID da transacao.
4. Quais campos _extrair_comprovante_cliente devolve hoje.

Somente leitura.
"""
import re
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO

PIX = "487355.pdf"
REMESSA = "18170500879259"

print("=" * 78)
print("1. COLUNAS DA TABELA")
print("=" * 78)
with db.cursor() as cur:
    cur.execute("PRAGMA table_info(reembolsos)")
    colunas = [r["name"] for r in cur.fetchall()]
print("  total de colunas:", len(colunas))
alvo = [c for c in colunas
        if any(t in c.lower() for t in ("autentic", "transac", "nosso", "id_", "hash"))]
print("  relacionadas:")
for c in alvo:
    print("    ", c)
if not alvo:
    print("    nenhuma coluna de autenticacao/transacao existe")

print()
print("=" * 78)
print("2. MAPEAMENTO NO export_excel.py")
print("=" * 78)
exp = Path("export_excel.py")
if exp.is_file():
    for i, linha in enumerate(
        exp.read_text(encoding="utf-8-sig", errors="ignore").splitlines(), 1
    ):
        b = linha.strip()
        if not b or b.startswith("#"):
            continue
        if re.search(r"autentic|transac|nosso_numero|autenticacao", b, re.I):
            print("  L%-4d %s" % (i, b[:88]))
else:
    print("  export_excel.py nao encontrado")

print()
print("=" * 78)
print("3. TEXTO BRUTO DO COMPROVANTE PIX")
print("=" * 78)
arq = None
for c in (Path(PIX), Path.cwd() / PIX,
          Path(PASTA_ANEXOS_PADRAO) / REMESSA / PIX):
    if c.is_file():
        arq = c
        break

if arq is None:
    print("  %s nao encontrado nesta pasta" % PIX)
else:
    try:
        import fitz
        doc = fitz.open(str(arq))
        texto = "\n".join(pg.get_text() for pg in doc)
        doc.close()
    except Exception as e:
        texto = ""
        print("  falha ao ler:", e)

    linhas = [l.rstrip() for l in texto.splitlines()]
    print("  %s | %d linha(s)" % (arq.name, len(linhas)))
    print()
    for i, linha in enumerate(linhas):
        if linha.strip():
            print("  %3d | %s" % (i, linha[:88]))

    print()
    print("  linhas com possivel ID de transacao ou autenticacao:")
    for i, linha in enumerate(linhas):
        if re.search(r"autentic|transa|e2e|end.?to.?end|id\s*[:.]|controle|"
                     r"documento|n[uú]mero", linha, re.I):
            print("  %3d | %s" % (i, linha[:88]))

print()
print("=" * 78)
print("4. CAMPOS QUE A EXTRACAO DE COMPROVANTE CLIENTE DEVOLVE HOJE")
print("=" * 78)
if arq is not None:
    try:
        dados = pdf_reader.extrair_por_tipo(arq, "COMPROVANTE_REEMBOLSO")
        for chave in sorted(dados):
            if chave in ("texto", "_rotulos", "estados"):
                continue
            print("  %-22s %s" % (chave, repr(dados[chave])[:60]))
        print()
        print("  rotulos usados:")
        for campo, rotulo in (dados.get("_rotulos") or {}).items():
            print("    %-20s %s" % (campo, rotulo[:60]))
    except Exception as e:
        print("  falha na extracao:", e)
