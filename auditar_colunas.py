"""Audita as 4 colunas antes de gravar em massa.

1. Formato dos 101 valores de autenticacao_cliente - procura lixo.
2. Contexto no texto: o que esta impresso ao redor da palavra.
3. Comprovantes do cliente: quantos sao PIX e quantos tem UUID.
4. As 34 remessas sem documento lido.

Somente leitura. Nao grava nada.
"""
import re
import json
from collections import Counter
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

LIMITE = 400


def manuais_de(reg):
    try:
        bruto = reg.get("campos_manuais")
        return json.loads(bruto) if bruto else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def localizar(reg, remessa, tipo):
    chave = {"COMPROVANTE_JADLOG": "caminho_comp_jadlog",
             "COMPROVANTE_REEMBOLSO": "caminho_comp_cliente"}[tipo]
    caminho = reg.get(chave)
    if caminho:
        p = Path(str(caminho))
        for c in (p, Path.cwd() / p,
                  Path(PASTA_ANEXOS_PADRAO) / remessa / p.name):
            if c.is_file():
                return c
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
        if achado == tipo:
            return f
    return None


def contexto(texto, chave):
    """Duas linhas ao redor da primeira ocorrencia da palavra."""
    linhas = texto.splitlines()
    for i, linha in enumerate(linhas):
        if re.search(chave, linha, re.I):
            ini = max(0, i - 1)
            fim = min(len(linhas), i + 3)
            return " / ".join(l.strip()[:44] for l in linhas[ini:fim] if l.strip())
    return ""


registros = db.listar()
print("=" * 78)
print("1. autenticacao_cliente: O QUE SERIA GRAVADO")
print("=" * 78)

valores = []
for reg in registros:
    remessa = reg.get("numero_remessa")
    manuais = manuais_de(reg)
    if "autenticacao_cliente" in manuais:
        continue
    arq = localizar(reg, remessa, "COMPROVANTE_REEMBOLSO")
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
    tem_pix = bool(re.search(r"pix\s*enviado|comprovante\s*de\s*transfer", texto, re.I))
    valores.append((remessa, str(v), arq.name, tem_pix, contexto(texto, r"autentica")))

print("  remessas com valor :", len(valores))
print("  tamanhos           :", dict(Counter(len(v) for _, v, _, _, _ in valores).most_common(8)))
com_uuid = sum(1 for _, v, _, _, _ in valores if re.fullmatch(r"[0-9a-f\-]{36}", v))
so_digitos = sum(1 for _, v, _, _, _ in valores if v.isdigit())
print("  parecem UUID       :", com_uuid)
print("  so digitos         :", so_digitos, " (<- CNPJ/documento? verificar)")
print("  marca PIX no texto :", sum(1 for _, _, _, p, _ in valores if p))

print()
print("  amostra de 15:")
for remessa, v, nome, tem_pix, ctx in valores[:15]:
    marca = " [PIX]" if tem_pix else ""
    print("  %-18s %-30s %s%s" % (remessa, v[:30], nome[:22], marca))
    if ctx:
        print("      texto: %s" % ctx[:88])

print()
print("=" * 78)
print("2. COMPROVANTE DO CLIENTE: PIX x BANCARIO")
print("=" * 78)
pix_com_uuid = pix_sem_uuid = bancario = sem_doc = 0
faltando_uuid = []
for reg in registros[:LIMITE]:
    remessa = reg.get("numero_remessa")
    arq = localizar(reg, remessa, "COMPROVANTE_REEMBOLSO")
    if arq is None:
        sem_doc += 1
        continue
    try:
        d = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_CLIENTE)
    except Exception:
        sem_doc += 1
        continue
    texto = d.get("texto") or ""
    if re.search(r"pix\s*enviado|comprovante\s*de\s*transfer", texto, re.I):
        if d.get("id_transacao"):
            pix_com_uuid += 1
        else:
            pix_sem_uuid += 1
            faltando_uuid.append((remessa, arq.name))
    else:
        bancario += 1

print("  amostra de %d remessas" % LIMITE)
print("  PIX com UUID lido     :", pix_com_uuid)
print("  PIX sem UUID          :", pix_sem_uuid, " <- investigar")
print("  layout bancario       :", bancario)
print("  sem comprovante lido  :", sem_doc)
for remessa, nome in faltando_uuid[:10]:
    print("     %-18s %s" % (remessa, nome[:40]))

print()
print("=" * 78)
print("3. AS 34 SEM DOCUMENTO LIDO")
print("=" * 78)
faltam = []
for reg in registros:
    remessa = reg.get("numero_remessa")
    tem = any(localizar(reg, remessa, t) for t in
              ("COMPROVANTE_JADLOG", "COMPROVANTE_REEMBOLSO"))
    if not tem:
        faltam.append((remessa, reg.get("status"),
                       Path(PASTA_ANEXOS_PADRAO, str(remessa)).is_dir()))
print("  remessas sem comprovante :", len(faltam))
por_status = Counter(s for _, s, _ in faltam)
print("  por status               :", dict(por_status))
print("  pasta existe             :", sum(1 for _, _, p in faltam if p))
for remessa, status, tem_pasta in faltam[:15]:
    print("     %-18s %-22s pasta=%s" % (remessa, status, tem_pasta))
