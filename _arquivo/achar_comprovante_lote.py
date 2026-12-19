"""O comprovante do lote existe no disco?

1. Por remessa do lote: status, caminho e valor do comprovante do cliente.
2. Existe PDF nas pastas do lote com valor igual a soma declarada?
3. O que e o PDF de 6 KB classificado como desconhecido.
4. A linha EMAIL=None com R$ 760,02.

Somente leitura.
"""
import hashlib
from collections import defaultdict
from pathlib import Path

import database as db
import openpyxl
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

# localiza a planilha
planilha = None
for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
    if pasta.is_dir():
        for f in pasta.iterdir():
            if f.is_file() and f.name.lower().startswith("junto"):
                planilha = f
                break
    if planilha:
        break

wb = openpyxl.load_workbook(planilha, read_only=True, data_only=True)
ws = wb[wb.sheetnames[0]]
linhas = list(ws.iter_rows(values_only=True))
wb.close()
cab = [str(c or "").strip().upper() for c in linhas[0]]
i_r, i_v, i_e = cab.index("REMESSA"), cab.index("VALOR"), cab.index("EMAIL")

lotes = defaultdict(list)
for r in linhas[1:]:
    if len(r) > max(i_r, i_v, i_e):
        lotes[str(r[i_e])].append((str(r[i_r]).strip(), r[i_v]))

print("=" * 70)
print("1. COMPROVANTE DO CLIENTE POR REMESSA DO LOTE")
print("=" * 70)
for lote in sorted(lotes, key=str):
    alvos = lotes[lote]
    soma = sum(float(v) for _, v in alvos if isinstance(v, (int, float)))
    print()
    print("  LOTE %s  (%d remessas, R$ %.2f)" % (lote, len(alvos), soma))
    com_comp = 0
    for rem, _ in alvos[:6]:
        reg = db.buscar_por_remessa(rem) or {}
        cc = reg.get("caminho_comp_cliente")
        if cc:
            com_comp += 1
        print("    %-16s %-22s comp_cliente=%s"
              % (rem, reg.get("status") or "NAO EXISTE",
                 Path(cc).name[:26] if cc else "NULL"))
    print("    -> com comprovante do cliente: %d de %d"
          % (com_comp, len(alvos)))

print()
print("=" * 70)
print("2. PDF COM VALOR IGUAL A SOMA DO LOTE")
print("=" * 70)
for lote in sorted(lotes, key=str):
    alvos = lotes[lote]
    soma = sum(float(v) for _, v in alvos if isinstance(v, (int, float)))
    achados = []
    vistos = set()
    for rem, _ in alvos:
        pasta = Path(PASTA_ANEXOS_PADRAO) / rem
        if not pasta.is_dir():
            continue
        for f in sorted(pasta.iterdir()):
            if not f.is_file() or f.suffix.lower() != ".pdf":
                continue
            try:
                h = hashlib.sha256(f.read_bytes()).hexdigest()[:10]
            except OSError:
                continue
            if h in vistos:
                continue
            vistos.add(h)
            try:
                d = pdf_reader.extrair_por_tipo(f, TipoDoc.COMP_CLIENTE)
            except Exception:
                continue
            v = d.get("valor_reembolso")
            if v and abs(float(v) - soma) <= 0.02:
                achados.append((rem, f.name, v))
    print("  LOTE %-4s soma R$ %8.2f -> %d arquivo(s) com esse valor"
          % (lote, soma, len(achados)))
    for rem, nome, v in achados[:4]:
        print("     %s/%s = R$ %.2f" % (rem, nome[:34], float(v)))

print()
print("=" * 70)
print("3. O PDF DE 6 KB DESCONHECIDO")
print("=" * 70)
alvo = None
for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if f.is_file() and f.name.startswith("jadlog81826112026"):
            alvo = f
            break
    if alvo:
        break
if alvo:
    from ocr_engine import extrair_texto
    texto = extrair_texto(alvo) or ""
    print("  %s (%.1f KB)" % (alvo.name, alvo.stat().st_size / 1024))
    for l in texto.splitlines()[:12]:
        if l.strip():
            print("    | %s" % l.strip()[:66])

print()
print("=" * 70)
print("4. A LINHA EMAIL=None (R$ 760,02)")
print("=" * 70)
for rem, v in lotes.get("None", []):
    reg = db.buscar_por_remessa(rem) or {}
    print("  %s  valor planilha R$ %s" % (rem, v))
    print("    status      :", reg.get("status") or "NAO EXISTE")
    print("    cnpj_guia   :", reg.get("cnpj_guia"))
    print("    cliente     :", (reg.get("cliente") or "")[:40])
    print("    valor_guia  :", reg.get("valor_guia"))
