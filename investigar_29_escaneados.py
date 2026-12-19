"""Tenta recuperar o banco nos 29 comprovantes NAO INFORMADO - ESCANEADO.

Para cada um:
  1. le o texto do comprovante (OCR se necessario)
  2. procura a palavra "instituicao" e mostra o trecho
  3. procura nome de banco por lista ampla, independente do rotulo
  4. roda a deteccao atual do projeto, se disponivel

Nada e gravado. No fim, diz quantos seriam recuperaveis e por qual regra.
"""
import re
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"

ALVO = "NAO INFORMADO - ESCANEADO"

# Lista ampla: nome -> padroes. Cobre abreviacoes e erros comuns de OCR.
BANCOS = [
    ("BANCO_DO_BRASIL", [r"banco\s+do\s+brasil", r"banco\s+brasil", r"\bbb\b"]),
    ("SANTANDER",       [r"santander"]),
    ("ITAU",            [r"ita[uú]", r"itaunibanco"]),
    ("INTER",           [r"banco\s+inter", r"\binter\b", r"intermedium"]),
    ("MERCADO_PAGO",    [r"mercado\s*pay", r"mercado\s*pago"]),
    ("SICREDI",         [r"sicredi"]),
    ("SICOOB",          [r"sicoob"]),
    ("CAIXA",           [r"caixa\s+econ", r"\bcaixa\b"]),
    ("VIACREDI",        [r"viacredi"]),
    ("NUBANK",          [r"nubank", r"nu\s+pagamentos"]),
    ("BRADESCO",        [r"bradesco"]),
    ("BANRISUL",        [r"banrisul"]),
    ("PAGSEGURO",       [r"pag\s*seguro"]),
    ("PICPAY",          [r"picpay"]),
    ("C6",              [r"\bc6\s+bank", r"banco\s+c6"]),
    ("BTG",             [r"\bbtg\b"]),
    ("SAFRA",           [r"\bsafra\b"]),
    ("ORIGINAL",        [r"banco\s+original"]),
    ("DAYCOVAL",        [r"daycoval"]),
    ("BMG",             [r"banco\s+bmg"]),
    ("STONE",           [r"\bstone\b"]),
    ("PAGBANK",         [r"pagbank"]),
    ("NEON",            [r"banco\s+neon"]),
    ("NEXT",            [r"banco\s+next"]),
    ("EFI",             [r"\befi\b", r"gerencianet"]),
]
COMP = [(n, [re.compile(p, re.I) for p in ps]) for n, ps in BANCOS]

RE_INST = re.compile(r"institui[cç][aã]o", re.I)


def achar_bancos(texto):
    achados = []
    for nome, padroes in COMP:
        if any(p.search(texto) for p in padroes):
            achados.append(nome)
    return achados


def trecho(texto, padrao, antes=60, depois=90):
    m = re.search(padrao, texto, re.I)
    if not m:
        return None
    i = max(0, m.start() - antes)
    j = min(len(texto), m.end() + depois)
    return " ".join(texto[i:j].split())


con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
linhas = [dict(r) for r in con.execute(
    "SELECT numero_remessa, caminho_comp_cliente, layout_comprovante "
    "FROM reembolsos WHERE instituicao_comprovante = ? "
    "ORDER BY numero_remessa", (ALVO,))]
con.close()

print("=" * 78)
print("OS %d COMPROVANTES MARCADOS '%s'" % (len(linhas), ALVO))
print("=" * 78)

try:
    from pdf_reader import extrair_por_tipo
    from config import TipoDoc
    TEM_LEITOR = True
except Exception as e:
    TEM_LEITOR = False
    print("  pdf_reader indisponivel: %s" % e)

try:
    import instituicao_detect as idt
    TEM_DETECT = hasattr(idt, "detectar") or hasattr(idt, "por_instituicao")
    print("  instituicao_detect: %s" % (
        "carregado" if TEM_DETECT else "carregado, sem funcao conhecida"))
except Exception as e:
    TEM_DETECT = False
    print("  instituicao_detect indisponivel: %s" % e)

resultados = []

for k, r in enumerate(linhas, 1):
    remessa = r["numero_remessa"]
    caminho = Path(r["caminho_comp_cliente"] or "")
    print()
    print("-" * 78)
    print("  [%d/%d] %s" % (k, len(linhas), remessa))
    print("         arquivo : %s" % caminho.name)
    print("         layout  : %s" % (r["layout_comprovante"] or "-"))

    if not caminho.is_file():
        print("         ESTADO  : arquivo NAO existe no disco (vinculo quebrado)")
        resultados.append({"remessa": remessa, "caso": "arquivo_ausente"})
        continue

    texto = ""
    if TEM_LEITOR:
        try:
            dados = extrair_por_tipo(caminho, TipoDoc.COMP_CLIENTE)
            texto = (dados.get("texto") or "").strip()
        except Exception as e:
            print("         LEITURA : falhou (%s)" % e)

    print("         texto   : %d caracteres" % len(texto))
    if not texto:
        print("         ESTADO  : sem texto legivel")
        resultados.append({"remessa": remessa, "caso": "sem_texto"})
        continue

    m_inst = RE_INST.search(texto)
    if m_inst:
        print("         'instituicao' ENCONTRADA:")
        print("           \"%s\"" % trecho(texto, RE_INST.pattern))
    else:
        print("         'instituicao' nao aparece no texto")

    bancos = achar_bancos(texto)
    print("         bancos no texto: %s" % (", ".join(bancos) if bancos else "(nenhum)"))

    for chave in ("pagador", "recebedor", "benefici"):
        t = trecho(texto, chave)
        if t:
            print("         %-11s: \"%s\"" % (chave + ":", t[:120]))

    caso = "sem_banco"
    sugestao = ""
    if len(bancos) == 1:
        caso = "recuperavel_unico"
        sugestao = bancos[0]
    elif len(bancos) > 1:
        caso = "ambiguo"
        sugestao = " | ".join(bancos)
    print("         -> %s%s" % (caso, (": " + sugestao) if sugestao else ""))
    resultados.append({"remessa": remessa, "caso": caso, "sugestao": sugestao,
                       "bancos": bancos, "tem_inst": bool(m_inst)})

print()
print("=" * 78)
print("RESUMO")
print("=" * 78)
contagem = {}
for r in resultados:
    contagem[r["caso"]] = contagem.get(r["caso"], 0) + 1
for caso in ("recuperavel_unico", "ambiguo", "sem_banco", "sem_texto", "arquivo_ausente"):
    if contagem.get(caso):
        print("  %-22s %d" % (caso, contagem[caso]))

rec = [r for r in resultados if r["caso"] == "recuperavel_unico"]
amb = [r for r in resultados if r["caso"] == "ambiguo"]
print()
if rec:
    print("  RECUPERAVEIS por regra de lista (1 banco no texto):")
    for r in rec:
        print("    %-18s %s" % (r["remessa"], r["sugestao"]))
if amb:
    print()
    print("  AMBIGUOS (mais de um banco no texto, precisa escolher regra):")
    for r in amb:
        print("    %-18s %s" % (r["remessa"], " | ".join(r["bancos"])))

print()
print("  LEITURA: 'recuperavel_unico' significa que o nome do banco esta no")
print("  texto mas fora do rotulo 'instituicao'. A deteccao atual exige o")
print("  rotulo; uma regra de fallback resolveria esses casos.")
print("fim. nada foi alterado.")
