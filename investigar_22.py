"""Investiga as 22 sem arquivo vinculado existente. Leitura apenas.

POR QUE ESTE SCRIPT EXISTE
    O aging_real.py concluiu "recuperavel por reprocessamento: 22", mas
    isso foi inferencia. Os nomes de arquivo (image001.png, image_1.png)
    sugerem imagens embutidas de e-mail, nao documento. Antes de propor
    reprocessamento, este script imprime o que existe de fato.

O QUE RESPONDE
    1. para cada uma das 22: os caminhos gravados no banco, crus, e
       quais existem; quantos arquivos a pasta tem; extensoes; tamanho
    2. se a pasta e COMPARTILHADA com outra remessa que tem vinculo
       (caso em que os documentos existem, mas pertencem a outra)
    3. proporcao de nomes genericos (image*, img*, foto*) contra nomes
       com significado
    4. com --ocr: classifica ate 3 imagens por pasta e diz se alguma
       parece guia ou comprovante
    5. onde estao hoje os PDFs das 3 faturas que sumiram do caminho

USO
    python investigar_22.py
    python investigar_22.py --ocr
    python investigar_22.py --csv
"""
import csv
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

OCR = "--ocr" in sys.argv
GRAVAR = "--csv" in sys.argv
GENERICO = re.compile(r"^(image|img|foto|photo|whatsapp|screenshot|"
                      r"captura|scan|doc|documento)[\s_\-]*\d*", re.I)
FATURAS = ("18226901055723", "18226901141285", "18226901149915")

print("=" * 78)
print("1. CAMINHOS CRUS DAS 22")
print("=" * 78)

with db.cursor() as c:
    c.execute("SELECT numero_remessa, status, cliente, valor_guia, "
              "data_vencimento, caminho_guia, caminho_comp_jadlog, "
              "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa")
    regs = [dict(r) for r in c.fetchall()]

todos = [x.strip() for r in regs
         for x in (r.get("caminho_guia"), r.get("caminho_comp_jadlog"),
                   r.get("caminho_comp_cliente")) if x and x.strip()]

raiz = Path(".")
if todos:
    try:
        raiz = Path(os.path.commonpath([os.path.abspath(x) for x in todos]))
        if raiz.is_file() or raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        pass

alvo = []
for r in regs:
    existentes = [c for c in ("caminho_guia", "caminho_comp_jadlog",
                              "caminho_comp_cliente")
                  if r.get(c) and Path(r[c]).is_file()]
    if not existentes:
        alvo.append(r)

print("  remessas sem arquivo vinculado existente : %d" % len(alvo))

vazios = [r for r in alvo if not any(r.get(c) for c in
          ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"))]
print("  destas, com os tres campos vazios       : %d" % len(vazios))
print("  destas, com caminho apontando p/ arquivo ausente : %d"
      % (len(alvo) - len(vazios)))

# pasta por remessa e quem mais usa a mesma pasta
pasta_de = {}
for r in alvo:
    for c in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        v = (r.get(c) or "").strip()
        if v:
            p = Path(v).parent
            if p.is_dir():
                pasta_de.setdefault(r["numero_remessa"], p)
                break
    if r["numero_remessa"] not in pasta_de:
        p = raiz / r["numero_remessa"]
        if p.is_dir():
            pasta_de[r["numero_remessa"]] = p

compartilhadas = Counter(str(p).lower() for p in pasta_de.values())

# outras remessas com vinculo apontando para a mesma pasta
outras_por_pasta = {}
for r in regs:
    if r["numero_remessa"] in pasta_de:
        continue
    for c in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        v = (r.get(c) or "").strip()
        if not v:
            continue
        p = Path(v).parent
        if not p.is_dir():
            continue
        outras_por_pasta.setdefault(str(p).lower(), []).append(
            (r["numero_remessa"], r.get("status"), Path(v).name))
        break

print()
print("=" * 78)
print("2. INVENTARIO DE CADA PASTA")
print("=" * 78)

linhas = []
for r in alvo:
    rem = r["numero_remessa"]
    pasta = pasta_de.get(rem)

    crus = {c: (r.get(c) or "") for c in
            ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente")}
    existe = {c: bool(v and Path(v).is_file()) for c, v in crus.items()}

    arquivos = []
    if pasta and pasta.is_dir():
        arquivos = [x for x in pasta.iterdir()
                    if x.is_file() and not x.name.startswith(".")]

    exts = Counter(x.suffix.lower() or "(sem ext)" for x in arquivos)
    genericos = sum(1 for x in arquivos if GENERICO.match(x.name))
    tamanho = sum(x.stat().st_size for x in arquivos) / (1024 * 1024)
    datas = []
    for x in arquivos:
        try:
            datas.append(datetime.fromtimestamp(x.stat().st_mtime))
        except Exception:
            pass
    mtime = min(datas) if datas else None
    dias = (datetime.now() - mtime).days if mtime else None

    compart = compartilhadas.get(str(pasta).lower(), 0) if pasta else 0
    outras = outras_por_pasta.get(str(pasta).lower(), []) if pasta else []

    print()
    print("-" * 78)
    print("  %s   %s" % (rem, r.get("status")))
    print("    vencimento : %s   valor : %s"
          % ((r.get("data_vencimento") or "-")[:10], r.get("valor_guia") or "-"))
    print("    pasta      : %s" % (pasta.name if pasta else "(nao localizada)"))
    for c, v in crus.items():
        if v:
            print("    %-22s %s -> %s"
                  % (c.replace("caminho_", ""), "EXISTE" if existe[c] else "AUSENTE",
                     Path(v).name[:44]))
    if arquivos:
        print("    arquivos   : %d   %.1f MB   modificado %s (%s dias)"
              % (len(arquivos), tamanho,
                 mtime.date().isoformat() if mtime else "-",
                 dias if dias is not None else "-"))
        print("    extensoes  : %s"
              % ", ".join("%s=%d" % (k, v) for k, v in exts.most_common(5)))
        print("    nomes genericos : %d de %d (%.0f%%)"
              % (genericos, len(arquivos),
                 100.0 * genericos / len(arquivos)))
        print("    amostra    : %s"
              % ", ".join(x.name for x in arquivos[:4])[:74])
    if compart > 1:
        print("    ATENCAO    : esta pasta e usada por %d remessas" % compart)
    if outras:
        print("    mesma pasta tem vinculo de :")
        for orem, ost, onome in outras[:3]:
            print("       %s (%s) %s" % (orem, ost, onome[:40]))

    linhas.append({
        "remessa": rem,
        "status": r.get("status") or "",
        "cliente": (r.get("cliente") or "")[:40],
        "vencimento": (r.get("data_vencimento") or "")[:10],
        "valor_guia": r.get("valor_guia"),
        "pasta": str(pasta) if pasta else "",
        "n_arquivos": len(arquivos),
        "mb": round(tamanho, 2),
        "exts": ", ".join("%s=%d" % (k, v) for k, v in exts.most_common(4)),
        "genericos": genericos,
        "compartilhada": compart,
        "outras_remessas": ";".join(o[0] for o in outras[:4]),
        "modificado": mtime.date().isoformat() if mtime else "",
        "dias": dias if dias is not None else "",
        "crus": ";".join("%s=%s" % (c, v) for c, v in crus.items() if v),
    })

# ------------------------------------------------------------- 3. OCR
if OCR:
    print()
    print("=" * 78)
    print("3. OCR NAS IMAGENS (ate 3 por pasta)")
    print("=" * 78)
    sys.path.insert(0, str(Path.cwd()))
    try:
        import importlib
        mod = importlib.import_module("document_classifier")
        fn = mod.classificar
    except Exception as e:
        print("  classificador indisponivel: %s" % e)
        fn = None

    IMG = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
    if fn:
        for r in alvo:
            pasta = pasta_de.get(r["numero_remessa"])
            if not pasta:
                continue
            imgs = [x for x in pasta.iterdir()
                    if x.is_file() and x.suffix.lower() in IMG][:3]
            if not imgs:
                continue
            print()
            print("  %s" % r["numero_remessa"])
            for x in imgs:
                try:
                    res = fn(x)
                    tipo = str(res[0] if isinstance(res, tuple) else res)
                except Exception as e:
                    tipo = "ERRO: %s" % type(e).__name__
                print("    %-44s -> %s" % (x.name[:44], tipo[:30]))
    else:
        print("  nada a fazer sem o classificador")

# ------------------------------------------------------------- 4. faturas
print()
print("=" * 78)
print("4. ONDE ESTAO OS PDFs DAS 3 FATURAS")
print("=" * 78)
nomes_procurados = set()
for r in regs:
    if r["numero_remessa"] in FATURAS:
        for c in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
            v = (r.get(c) or "").strip()
            if v:
                nomes_procurados.add(Path(v).name.lower())

print("  nomes gravados no banco : %s"
      % (", ".join(sorted(nomes_procurados)) or "(nenhum)"))

achados = {}
if raiz.is_dir():
    for x in raiz.rglob("*"):
        if x.is_file() and x.name.lower() in nomes_procurados:
            achados.setdefault(x.name.lower(), []).append(x)

for nome in sorted(nomes_procurados):
    locais = achados.get(nome, [])
    if locais:
        print("  %-40s %d copia(s)" % (nome[:40], len(locais)))
        for p in locais[:2]:
            print("     %s" % p)
    else:
        print("  %-40s NAO ENCONTRADO no disco" % nome[:40])

# procurar por invoice/fatura na arvore, caso o nome tenha mudado
print()
print("  PDFs com 'invoice' ou 'fatura' no nome, em toda a arvore:")
achados_inv = [x for x in raiz.rglob("*.pdf")
               if re.search(r"invoice|fatura", x.name, re.I)] if raiz.is_dir() else []
for p in achados_inv[:10]:
    print("     %s" % p.relative_to(raiz))
if not achados_inv:
    print("     (nenhum)")

# ------------------------------------------------------------- resumo
print()
print("=" * 78)
print("RESUMO")
print("=" * 78)
soma_gen = sum(l["genericos"] for l in linhas)
soma_arq = sum(l["n_arquivos"] for l in linhas)
print("  remessas analisadas        : %d" % len(linhas))
print("  arquivos totais nas pastas : %d" % soma_arq)
print("  destes, nomes genericos    : %d (%.0f%%)"
      % (soma_gen, 100.0 * soma_gen / soma_arq if soma_arq else 0))
print("  pastas compartilhadas      : %d"
      % sum(1 for l in linhas if l["compartilhada"] > 1))
print("  pastas com 1 remessa       : %d"
      % sum(1 for l in linhas if l["compartilhada"] <= 1))
print()
print("  Muito nome generico e pasta com dezenas de arquivos indicam")
print("  despejo de e-mail, nao documento. Nesse caso reprocessar nao")
print("  recupera nada, e a remessa depende da origem.")

if GRAVAR and linhas:
    destino = Path("_investigar_22.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    print()
    print("  csv: %s" % destino.resolve())

print()
print("fim. nada foi alterado.")
