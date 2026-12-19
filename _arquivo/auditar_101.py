"""Auditoria focada: os valores de autenticacao_cliente sao reais?

Le apenas as remessas que receberiam o valor (coluna vazia + valor extraido
+ nao corrigida a mao). Mostra o valor, o arquivo, o texto ao redor da
palavra "autenticacao" e se o documento e PIX.

Procura tres sinais de lixo:
  - valor so com digitos (pode ser CNPJ/documento)
  - documento com marca de PIX (PIX nao tem autenticacao)
  - nenhuma ocorrencia da palavra no texto

Somente leitura.
"""
import json
import re
from collections import Counter
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

PIX = re.compile(r"pix\s*enviado|comprovante\s*de\s*transfer|recebendo|enviando", re.I)
PALAVRA = re.compile(r"autentica[cç][aã]o", re.I)


def manuais(reg):
    try:
        b = reg.get("campos_manuais")
        return json.loads(b) if b else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def localizar(reg, remessa):
    c = reg.get("caminho_comp_cliente")
    if c:
        p = Path(str(c))
        for cand in (p, Path.cwd() / p,
                     Path(PASTA_ANEXOS_PADRAO) / remessa / p.name):
            if cand.is_file():
                return cand
    pasta = Path(PASTA_ANEXOS_PADRAO) / remessa
    if not pasta.is_dir():
        return None
    try:
        from document_classifier import classificar
    except Exception:
        return None
    for f in sorted(pasta.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".pdf":
            continue
        try:
            achado, _ = classificar(f)
        except Exception:
            continue
        if achado == TipoDoc.COMP_CLIENTE:
            return f
    return None


def contexto(texto):
    linhas = texto.splitlines()
    for i, linha in enumerate(linhas):
        if PALAVRA.search(linha):
            faixa = linhas[max(0, i - 1): i + 3]
            return " / ".join(t.strip()[:40] for t in faixa if t.strip())
    return ""


casos = []
for reg in db.listar():
    if reg.get("autenticacao_cliente"):
        continue
    remessa = reg.get("numero_remessa")
    if "autenticacao_cliente" in manuais(reg):
        continue
    arq = localizar(reg, remessa)
    if arq is None:
        continue
    try:
        d = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_CLIENTE)
    except Exception:
        continue
    v = d.get("autenticacao")
    if not v:
        continue
    texto = d.get("texto") or ""
    casos.append({
        "remessa": remessa,
        "valor": str(v),
        "arquivo": arq.name,
        "pix": bool(PIX.search(texto)),
        "tem_palavra": bool(PALAVRA.search(texto)),
        "ctx": contexto(texto),
    })

print("=" * 78)
print("AUTENTICACAO_CLIENTE: %d valores a gravar" % len(casos))
print("=" * 78)
print("  tamanhos       :", dict(Counter(len(c["valor"]) for c in casos).most_common(6)))
print("  so digitos     :", sum(1 for c in casos if c["valor"].isdigit()),
      " <- suspeito")
print("  com marca PIX  :", sum(1 for c in casos if c["pix"]), " <- suspeito")
print("  sem a palavra  :", sum(1 for c in casos if not c["tem_palavra"]), " <- suspeito")
print("  formato BB     :", sum(1 for c in casos
                               if re.fullmatch(r"[A-Z0-9.\-]{15,}", c["valor"])),
      " (A.051.BB9... = correto)")
print()
print("  amostra de 20:")
for c in casos[:20]:
    alerta = ""
    if c["valor"].isdigit():
        alerta = " [SO DIGITOS]"
    elif c["pix"]:
        alerta = " [PIX]"
    elif not c["tem_palavra"]:
        alerta = " [SEM PALAVRA]"
    print("  %-18s %-26s %-22s%s" % (c["remessa"], c["valor"][:26],
                                     c["arquivo"][:22], alerta))
    if c["ctx"]:
        print("      %s" % c["ctx"][:92])

print()
print("=" * 78)
print("DENTRO DAS 27 PASTAS")
print("=" * 78)
vazias = 0
for remessa in ("18242900363820", "18242900333117", "18242900330428",
                "18242900324703", "18240000441085"):
    pasta = Path(PASTA_ANEXOS_PADRAO) / remessa
    if not pasta.is_dir():
        continue
    arquivos = [f for f in pasta.iterdir() if f.is_file()]
    print("  %s  (%d arquivo(s))" % (remessa, len(arquivos)))
    for f in sorted(arquivos)[:8]:
        kb = f.stat().st_size / 1024
        print("     %-34s %7.1f KB  %s" % (f.name[:34], kb, f.suffix.lower()))
