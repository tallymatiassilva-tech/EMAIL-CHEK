"""Leitura final do agrupado: o que o persistence faz com quitados,
qual o valor real do comprovante unico e quem forma cada lote.

Somente leitura.
"""
import hashlib
import inspect
from collections import defaultdict
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

print("=" * 70)
print("1. O QUE O persistence FAZ COM quitados")
print("=" * 70)
try:
    import persistence
    for nome in ("salvar_resultado",):
        fn = getattr(persistence, nome, None)
        if fn is None:
            print("  %s nao existe" % nome)
            continue
        src = inspect.getsource(fn)
        print("  %s: %d linha(s)" % (nome, len(src.splitlines())))
        print("    cita quitados:", "quitados" in src)
        for i, l in enumerate(src.splitlines(), 1):
            b = l.strip()
            if any(k in b for k in ("quitados", "UPDATE", "status",
                                    "numero_remessa", "for ", "lote")):
                print("    L%-3d %s" % (i, b[:68]))
except Exception as e:
    print("  erro:", e)

print()
print("=" * 70)
print("2. O COMPROVANTE UNICO (hash 6eab58e2)")
print("=" * 70)
alvo = None
for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if not f.is_file() or f.suffix.lower() not in (".pdf", ".png", ".jpg"):
            continue
        try:
            h = hashlib.sha256(f.read_bytes()).hexdigest()[:8]
        except OSError:
            continue
        if h == "6eab58e2":
            alvo = (pasta.name, f)
            break
    if alvo:
        break

if alvo:
    pasta, arquivo = alvo
    print("  arquivo: %s/%s (%.1f KB)"
          % (pasta, arquivo.name, arquivo.stat().st_size / 1024))
    from document_classifier import classificar
    tipo, score = classificar(arquivo)
    print("  tipo   : %s (score %.0f)" % (tipo, score))
    if tipo in (TipoDoc.COMP_CLIENTE, TipoDoc.COMP_JADLOG):
        d = pdf_reader.extrair_por_tipo(arquivo, tipo)
        for k in ("valor_reembolso", "data_reembolso", "cnpj_pagador",
                  "nome_pagador", "valor_pago_jadlog", "data_pagamento_jadlog"):
            if d.get(k):
                print("  %-22s %r" % (k, d[k]))
else:
    print("  nao encontrado no disco")

print()
print("=" * 70)
print("3. COMPOSICAO DE CADA LOTE")
print("=" * 70)
import openpyxl
planilha = None
for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if f.is_file() and f.name.lower().startswith("junto"):
            planilha = f
            break
    if planilha:
        break

if planilha:
    wb = openpyxl.load_workbook(planilha, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    linhas = list(ws.iter_rows(values_only=True))
    wb.close()
    cab = [str(c or "").strip().upper() for c in linhas[0]]
    i_r = cab.index("REMESSA")
    i_v = cab.index("VALOR")
    i_e = cab.index("EMAIL")

    lotes = defaultdict(list)
    for r in linhas[1:]:
        if len(r) <= max(i_r, i_v, i_e):
            continue
        lotes[str(r[i_e])].append((str(r[i_r]).strip(), r[i_v]))

    for lote in sorted(lotes):
        itens = lotes[lote]
        soma = sum(float(v) for _, v in itens if isinstance(v, (int, float)))
        cnpjs = set()
        for rem, _ in itens:
            reg = db.buscar_por_remessa(rem) or {}
            c = reg.get("cnpj_cliente")
            if c:
                cnpjs.add(str(c))
        print("  EMAIL=%-4s %2d remessa(s)  R$ %8.2f  CNPJ(s): %d"
              % (lote, len(itens), soma, len(cnpjs)))

print()
print("=" * 70)
print("4. QUANTOS PENDENTES O MOTOR VERIA POR REMESSA")
print("=" * 70)
try:
    from conciliation_engine import _buscar_pendentes
    for rem in list(lotes["1"])[:3]:
        reg = db.buscar_por_remessa(rem[0]) or {}
        cnpj = str(reg.get("cnpj_cliente") or "")
        pend = _buscar_pendentes(cnpj, rem[0])
        print("  %s  cnpj=%s  pendentes vistos=%d"
              % (rem[0], cnpj[-6:] or "vazio", len(pend)))
except Exception as e:
    print("  erro:", e)
