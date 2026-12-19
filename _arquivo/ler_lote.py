"""Leitura do pagamento agrupado: codigo instalado, lote da planilha e comprovante.

POR QUE ESTE SCRIPT
    A simulacao anterior comparou uma linha com ela mesma e deu CONFERIDO
    em tudo - nao provou nada. E o codigo do docx nao corresponde ao
    arquivo instalado: _combinacoes_validas devolveu 1 combinacao com
    valor_reembolso_esperado nulo, o que aquela versao nao faria.

O QUE LE
    1. Fonte real de _combinacoes_validas e o trecho que decide AGRUPADO.
    2. junto.xlsx: remessas, valores da coluna EMAIL, soma por EMAIL.
    3. As remessas do lote no banco e os arquivos das pastas, por hash.

Saida limitada de proposito.
Somente leitura.
"""
import hashlib
import inspect
from collections import Counter, defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

print("=" * 70)
print("1. CODIGO INSTALADO")
print("=" * 70)
import conciliation_engine as ce

try:
    for l in inspect.getsource(ce._combinacoes_validas).splitlines()[:28]:
        if l.strip():
            print("  " + l[:76])
except Exception as e:
    print("  erro:", e)

print()
try:
    src = inspect.getsource(ce.conciliar_reembolso_cliente)
    print("  chama _escolher_por_fifo:", "_escolher_por_fifo" in src)
    for l in src.splitlines():
        b = l.strip()
        if any(k in b for k in ("_combinacoes_validas(", "len(combos)",
                                "AGRUPADO", "_escolher_por_fifo")):
            print("  | " + b[:74])
except Exception as e:
    print("  erro:", e)

print()
print("=" * 70)
print("2. PLANILHA junto.xlsx")
print("=" * 70)
import openpyxl

alvos = []
for pasta in Path(PASTA_ANEXOS_PADRAO).iterdir():
    if not pasta.is_dir():
        continue
    for f in pasta.iterdir():
        if f.is_file() and f.name.lower().startswith("junto"):
            alvos.append((pasta.name, f))

por_hash = defaultdict(list)
for nome_pasta, f in alvos:
    por_hash[hashlib.sha256(f.read_bytes()).hexdigest()[:10]].append(
        (nome_pasta, f))

lote_remessas = []
for h, itens in por_hash.items():
    wb = openpyxl.load_workbook(itens[0][1], read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    linhas = list(ws.iter_rows(values_only=True))
    wb.close()
    cab = [str(c or "").strip().upper() for c in linhas[0]]
    dados = linhas[1:]
    print("  hash=%s  %d pasta(s)  %d linha(s)" % (h, len(itens), len(dados)))
    print("  cabecalho:", cab)

    rpos = next((i for i, c in enumerate(cab) if "REMESSA" in c), 0)
    vpos = next((i for i, c in enumerate(cab) if "VALOR" in c), None)
    epos = next((i for i, c in enumerate(cab) if "EMAIL" in c), None)

    if epos is not None:
        grupos = defaultdict(lambda: [0, 0.0])
        for r in dados:
            k = str(r[epos]) if len(r) > epos else "?"
            grupos[k][0] += 1
            if vpos is not None and len(r) > vpos and isinstance(r[vpos], (int, float)):
                grupos[k][1] += float(r[vpos])
        for k in sorted(grupos):
            n, soma = grupos[k]
            print("    EMAIL=%-4s -> %2d remessa(s)  soma R$ %.2f" % (k, n, soma))

    if vpos is not None:
        vals = [float(r[vpos]) for r in dados
                if len(r) > vpos and isinstance(r[vpos], (int, float))]
        print("  total VALOR : R$ %.2f em %d lancamento(s)"
              % (sum(vals), len(vals)))

    lote_remessas = [str(r[rpos]).strip() for r in dados if len(r) > rpos]
    print("  remessas    :", len(lote_remessas),
          "| amostra:", lote_remessas[:3])

print()
print("=" * 70)
print("3. REMESSAS DO LOTE NO BANCO E ARQUIVOS DAS PASTAS")
print("=" * 70)
vistos_hash = defaultdict(list)
for rem in lote_remessas[:20]:
    reg = db.buscar_por_remessa(rem) or {}
    pasta = Path(PASTA_ANEXOS_PADRAO) / rem
    arquivos = []
    if pasta.is_dir():
        arquivos = [f for f in pasta.iterdir()
                    if f.is_file() and f.suffix.lower() != ".xlsx"]
    hashes = []
    for f in arquivos:
        try:
            hashes.append(hashlib.sha256(f.read_bytes()).hexdigest()[:8])
            vistos_hash[hashes[-1]].append(rem)
        except OSError:
            pass
    print("  %-16s %-22s %2d arq  %s"
          % (rem, reg.get("status") or "NAO EXISTE", len(arquivos),
             " ".join(hashes[:3])))

print()
print("  hash repetido entre remessas do lote:")
for hh, rems in sorted(vistos_hash.items(), key=lambda kv: -len(kv[1]))[:5]:
    if len(rems) > 1:
        print("    %s -> %d remessa(s): %s" % (hh, len(rems), rems[:4]))
