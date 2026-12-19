"""Responde: das 755 sem comprovante do cliente, quais TEM o arquivo na pasta?

LE SOMENTE. Nao grava no banco, nao move arquivo, nao altera nada.

CORRIGE TRES ERROS DA ANALISE ANTERIOR
    1. NAMERROR
       safe_sig() era usada antes de ser definida. Movida para cima.

    2. DUPLICATAS
       O teste antigo comparava nome de arquivo com nome gravado. O
       projeto gera copias com sufixo _1, _2, _3. Se X1.pdf esta
       vinculado e X1_1.pdf e copia, o segundo contava como orfao sem
       ser. Os 20 arquivos da amostra anterior terminavam todos em _1,
       o que mostra o tamanho do ruido. Agora a comparacao e por tres
       criterios, nesta ordem: nome exato, md5 do conteudo e nome
       normalizado (sem o sufixo _N).

    3. CLASSIFICADOR ERRADO
       A analise anterior usou classificador_conteudo.classificar, que
       recebe TEXTO. O pipeline usa document_classifier.classificar, que
       recebe CAMINHO. Sao modulos diferentes. Este script usa o do
       pipeline.

COMO DECIDE
    Para cada remessa sem comprovante do cliente, olha os PDFs da pasta:
      TEM_COMPROVANTE_NAO_VINCULADO -> existe arquivo que o pipeline
          classificaria como comprovante do cliente e o banco nao gravou.
          Aqui a resposta e: layout nao identificado.
      SO_GUIA_E_JADLOG -> pasta tem guia e comprovante Jadlog, mas nenhum
          documento do cliente. O reembolso nao foi recebido.
      SEM_TEXTO_LEGIVEL -> PDFs sem camada de texto. So OCR resolve.

USO
    python conferir_755.py             # amostra de 120 remessas
    python conferir_755.py --todas     # as 755 (mais lento, usa OCR)
"""
import hashlib
import importlib
import inspect
import os
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

TODAS = "--todas" in sys.argv
LIMITE = None if TODAS else 120
IGNORAR = {".venv", "venv", "__pycache__", ".git", ".idea", ".vscode",
           "node_modules", "exportacoes"}
TETO_PDFS = 6


def assinatura(fn):
    """Assinatura legivel, ou '()' quando nao der para inspecionar."""
    try:
        return str(inspect.signature(fn))
    except Exception:
        return "()"


def md5(caminho, limite=1 << 20):
    """md5 do arquivo, lendo so o primeiro MB (rapido e suficiente)."""
    h = hashlib.md5()
    try:
        with open(caminho, "rb") as f:
            h.update(f.read(limite))
        return h.hexdigest()
    except Exception:
        return ""


def normalizar(nome):
    """Nome sem o sufixo de copia _1, _2, _3 antes da extensao."""
    return re.sub(r"_\d+$", "", Path(nome).stem.lower())


# ------------------------------------------------------------- classificador
classificar = None
nome_usado = ""
for nome_mod in ("document_classifier", "classificador_conteudo"):
    try:
        mod = importlib.import_module(nome_mod)
    except Exception:
        continue
    if hasattr(mod, "classificar"):
        classificar = getattr(mod, "classificar")
        nome_usado = nome_mod
        break

if classificar is None:
    raise SystemExit("nenhum classificador encontrado")

print("classificador: %s.classificar%s" % (nome_usado, assinatura(classificar)))

try:
    from config import TipoDoc
    TIPOS_CLIENTE = {str(TipoDoc.COMP_CLIENTE)}
except Exception:
    TIPOS_CLIENTE = {"COMPROVANTE_CLIENTE", "COMPROVANTE_REEMBOLSO"}

print("tipos aceitos como comprovante do cliente: %s"
      % ", ".join(sorted(TIPOS_CLIENTE)))

# ------------------------------------------------------------- estado do banco
with db.cursor() as c:
    c.execute(
        "SELECT numero_remessa, cliente, status, caminho_guia, "
        "caminho_comp_jadlog, caminho_comp_cliente FROM reembolsos "
        "ORDER BY numero_remessa"
    )
    regs = [dict(r) for r in c.fetchall()]


def p(r, col):
    return (r.get(col) or "").strip()


caminhos_gravados = [(p(r, c), r["numero_remessa"])
                     for r in regs
                     for c in ("caminho_guia", "caminho_comp_jadlog",
                               "caminho_comp_cliente") if p(r, c)]

nomes_vinculados = {Path(x).name.lower() for x, _ in caminhos_gravados}
nomes_norm = {normalizar(Path(x).name) for x, _ in caminhos_gravados}

# md5 dos arquivos do banco que existem no disco (para pegar copia com
# outro nome, que o nome normalizado nao pega)
md5_vinculados = set()
for x, _ in caminhos_gravados:
    if Path(x).is_file():
        d = md5(x)
        if d:
            md5_vinculados.add(d)

print("arquivos com caminho gravado : %d" % len(caminhos_gravados))
print("  nomes distintos             : %d" % len(nomes_vinculados))
print("  md5 calculados             : %d" % len(md5_vinculados))

sem = [r for r in regs if not p(r, "caminho_comp_cliente")]
alvo = sem[:LIMITE] if LIMITE else sem

raiz = Path(".")
if caminhos_gravados:
    try:
        raiz = Path(os.path.commonpath(
            [os.path.abspath(x) for x, _ in caminhos_gravados]))
        if raiz.suffix:
            raiz = raiz.parent
    except ValueError:
        raiz = Path(".")

print()
print("=" * 78)
print("ANALISE DE %d DE %d REMESSAS SEM COMPROVANTE DO CLIENTE"
      % (len(alvo), len(sem)))
print("=" * 78)

cont = Counter()
detalhe = []
copias = 0
falhas_cls = 0
pastas_idx = {}

for i, r in enumerate(alvo, 1):
    if i % 25 == 0:
        print("  ... %d/%d" % (i, len(alvo)))

    pasta = None
    for col in ("caminho_comp_jadlog", "caminho_guia"):
        if p(r, col):
            cand = Path(p(r, col)).parent
            if cand.is_dir():
                pasta = cand
                break
    if pasta is None:
        if not pastas_idx:
            pastas_idx.update(
                {d.name: d for d in raiz.rglob("*")
                 if d.is_dir() and not any(x in IGNORAR for x in d.parts)}
            )
        pasta = pastas_idx.get(r["numero_remessa"])

    if pasta is None or not pasta.is_dir():
        cont["PASTA_NAO_LOCALIZADA"] += 1
        detalhe.append((r, "PASTA_NAO_LOCALIZADA", []))
        continue

    pdfs = [x for x in pasta.glob("*.pdf")
            if not any(parte in IGNORAR for parte in x.parts)]
    if not pdfs:
        cont["SEM_PDF_NA_PASTA"] += 1
        detalhe.append((r, "SEM_PDF_NA_PASTA", []))
        continue

    novos = []
    for x in pdfs:
        if x.name.lower() in nomes_vinculados:
            continue
        if normalizar(x.name) in nomes_norm:
            copias += 1
            continue
        d = md5(x)
        if d and d in md5_vinculados:
            copias += 1
            continue
        novos.append(x)

    if not novos:
        cont["SO_ARQUIVO_JA_VINCULADO"] += 1
        detalhe.append((r, "SO_ARQUIVO_JA_VINCULADO", pdfs))
        continue

    achou, tem_texto = None, False
    for x in novos[:TETO_PDFS]:
        try:
            res = classificar(str(x))
            tipo = res[0] if isinstance(res, tuple) else res
        except Exception:
            falhas_cls += 1
            continue
        tipo_str = str(tipo)
        if tipo_str and tipo_str != "DOCUMENTO_DESCONHECIDO":
            tem_texto = True
        if tipo_str in TIPOS_CLIENTE:
            achou = (x, tipo_str)
            break

    if achou:
        cont["TEM_COMPROVANTE_NAO_VINCULADO"] += 1
        detalhe.append((r, "TEM_COMPROVANTE_NAO_VINCULADO", [achou[0]]))
    elif tem_texto:
        cont["SO_GUIA_E_JADLOG"] += 1
        detalhe.append((r, "SO_GUIA_E_JADLOG", novos))
    else:
        cont["SEM_TEXTO_LEGIVEL"] += 1
        detalhe.append((r, "SEM_TEXTO_LEGIVEL", novos))

print()
print("=" * 78)
print("RESULTADO DA AMOSTRA")
print("=" * 78)
for k, v in cont.most_common():
    print("  %-34s %4d" % (k, v))
print()
print("  copias ignoradas (nome, _N ou md5)         %4d" % copias)
print("  falhas de classificacao                    %4d" % falhas_cls)

for chave, titulo in (
    ("TEM_COMPROVANTE_NAO_VINCULADO",
     "TEM COMPROVANTE NA PASTA E O BANCO NAO VINCULOU"),
    ("SO_GUIA_E_JADLOG", "SO GUIA E COMPROVANTE JADLOG (nao recebido)"),
    ("SEM_TEXTO_LEGIVEL", "SEM CAMADA DE TEXTO (so OCR resolve)"),
):
    itens = [d for d in detalhe if d[1] == chave]
    if not itens:
        continue
    print()
    print("=" * 78)
    print("%s - %d caso(s)" % (titulo, len(itens)))
    print("=" * 78)
    for r, _, arqs in itens[:20]:
        print("  %-18s %-22s %s" % (r["numero_remessa"],
                                    (r.get("status") or "-")[:22],
                                    ", ".join(x.name[:32] for x in arqs)))
    if len(itens) > 20:
        print("  ... e %d outros" % (len(itens) - 20))

print()
print("=" * 78)
print("VEREDITO")
print("=" * 78)
n_cli = cont.get("TEM_COMPROVANTE_NAO_VINCULADO", 0)
n_jad = cont.get("SO_GUIA_E_JADLOG", 0)
n_txt = cont.get("SEM_TEXTO_LEGIVEL", 0)
total = len(alvo)

if n_cli:
    print("  %d de %d (%.1f%%) tem comprovante do cliente na pasta e o banco"
          % (n_cli, total, 100.0 * n_cli / total))
    print("  nao vinculou. Nessas, a falha e de identificacao do layout,")
    print("  e a sua hipotese inicial estava certa para esse grupo.")
else:
    print("  Nenhuma remessa da amostra tem comprovante do cliente na pasta")
    print("  que o banco deixou de vincular. O app nao errou a identificacao.")

if n_jad:
    print()
    print("  %d de %d (%.1f%%) so tem guia e comprovante Jadlog. O cliente"
          % (n_jad, total, 100.0 * n_jad / total))
    print("  ainda nao reembolsou, entao AGUARDANDO_REEMBOLSO esta correto.")

if n_txt:
    print()
    print("  %d so tem PDF sem camada de texto. O banco nao pode ver o" % n_txt)
    print("  conteudo sem OCR.")

print()
print("fim. nada foi alterado.")
