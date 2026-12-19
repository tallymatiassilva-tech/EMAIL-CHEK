"""Quem recupera os 29: o detector inline do pipeline ou o modulo v7?

1. Mostra os valores distintos com repr e ord(), para revelar por que
   a comparacao exata falhou (hifen, espaco, acento).
2. Seleciona por LIKE '%ESCANEADO%'.
3. Para cada arquivo, roda os dois detectores e compara.
4. Diz quantos o v7 recupera que o pipeline perde.
"""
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

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

print("=" * 78)
print("1. POR QUE A COMPARACAO EXATA FALHOU")
print("=" * 78)
for r in con.execute(
    "SELECT instituicao_comprovante AS v, COUNT(*) AS n "
    "FROM reembolsos GROUP BY instituicao_comprovante "
    "ORDER BY n DESC"
):
    v = r["v"]
    if v and "ESCANE" in v.upper():
        print("  valor : %r" % v)
        print("  tamanho: %d caracteres" % len(v))
        print("  codigos: %s" % [hex(ord(c)) for c in v])
        print("  remessas: %d" % r["n"])
print()
print("  comparando com o alvo que usei no script anterior:")
alvo = "NAO INFORMADO - ESCANEADO"
print("  alvo : %r" % alvo)
print("  tamanho: %d" % len(alvo))

print()
print("=" * 78)
print("2. SELECAO POR LIKE")
print("=" * 78)
linhas = [dict(r) for r in con.execute(
    "SELECT numero_remessa, caminho_comp_cliente, layout_comprovante, "
    "instituicao_comprovante FROM reembolsos "
    "WHERE instituicao_comprovante LIKE '%ESCANE%' ORDER BY numero_remessa"
)]
con.close()
print("  encontrados: %d" % len(linhas))

if not linhas:
    print("  nada a analisar. Pare aqui e cole esta saida.")
    raise SystemExit(0)

print()
print("=" * 78)
print("3. DETECTORES")
print("=" * 78)

try:
    from pdf_reader import extrair_por_tipo
    from config import TipoDoc
except Exception as e:
    raise SystemExit("pdf_reader indisponivel: %s" % e)

# --- detector inline do pipeline
try:
    import pipeline as pl
    DET_PIPE = getattr(pl, "_instituicao_e_layout", None)
    print("  pipeline._instituicao_e_layout : %s"
          % ("disponivel" if DET_PIPE else "NAO EXISTE"))
except Exception as e:
    DET_PIPE = None
    print("  pipeline : falhou ao importar (%s)" % e)

# --- modulo instituicao_detect v7
DET_V7 = None
try:
    import instituicao_detect as idt
    import inspect
    cands = []
    for nome, fn in vars(idt).items():
        if nome.startswith("_") or not callable(fn):
            continue
        if not inspect.isfunction(fn):
            continue
        params = [p for p in inspect.signature(fn).parameters.values()
                  if p.default is inspect.Parameter.empty
                  and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        if len(params) == 1:
            cands.append((nome, fn))
    print("  instituicao_detect v7           : %d funcao(oes) de 1 argumento"
          % len(cands))
    for nome, fn in cands:
        print("      %s%s" % (nome, inspect.signature(fn)))
    for pref in ("detectar", "detectar_instituicao", "instituicao", "detectar_banco"):
        for nome, fn in cands:
            if nome == pref:
                DET_V7 = fn
                print("  usando: %s" % nome)
                break
        if DET_V7:
            break
    if DET_V7 is None and cands:
        DET_V7 = cands[0][1]
        print("  usando (fallback): %s" % cands[0][0])
except Exception as e:
    print("  instituicao_detect : falhou (%s)" % e)


def chamar(fn, texto):
    """Chama o detector e normaliza a resposta em string."""
    try:
        r = fn(texto)
    except Exception as e:
        return "ERRO: %s" % e
    if isinstance(r, str):
        return r or "(vazio)"
    if isinstance(r, tuple):
        return str(r[0]) if r else "(vazio)"
    if isinstance(r, dict):
        for k in ("instituicao", "nome", "banco"):
            if k in r:
                return str(r[k])
        return str(r)[:60]
    return str(r)[:60]


print()
print("=" * 78)
print("4. ARQUIVO POR ARQUIVO")
print("=" * 78)

v7_recupera = 0
pipe_recupera = 0
ilegiveis = []
ausentes = []

for k, r in enumerate(linhas, 1):
    remessa = r["numero_remessa"]
    caminho = Path(r["caminho_comp_cliente"] or "")
    print()
    print("  [%d/%d] %s  (%s)" % (k, len(linhas), remessa, caminho.name))

    if not caminho.is_file():
        print("         arquivo NAO existe no disco")
        ausentes.append(remessa)
        continue

    try:
        texto = (extrair_por_tipo(caminho, TipoDoc.COMP_CLIENTE).get("texto")
                 or "").strip()
    except Exception as e:
        print("         leitura falhou: %s" % e)
        ilegiveis.append(remessa)
        continue

    if not texto:
        print("         sem texto legivel (OCR vazio)")
        ilegiveis.append(remessa)
        continue

    print("         texto: %d caracteres" % len(texto))

    if DET_PIPE:
        v = chamar(DET_PIPE, texto)
        if isinstance(DET_PIPE(texto) if False else None, type(None)):
            pass
        try:
            res = DET_PIPE(texto)
            if isinstance(res, tuple) and len(res) == 2:
                v = str(res[0])
            elif isinstance(res, tuple):
                v = str(res[0])
        except Exception:
            pass
        print("         pipeline : %s" % v[:50])
        if v and "NAO INFORMADO" not in v.upper() and "ERRO" not in v.upper():
            pipe_recupera += 1

    if DET_V7:
        v7 = chamar(DET_V7, texto)
        print("         v7       : %s" % v7[:50])
        if v7 and "NAO INFORMADO" not in v7.upper() and "ERRO" not in v7.upper() \
                and v7 != "(vazio)":
            v7_recupera += 1

print()
print("=" * 78)
print("RESUMO")
print("=" * 78)
print("  analisados              : %d" % len(linhas))
print("  arquivo ausente no disco: %d" % len(ausentes))
print("  ilegiveis ou sem texto  : %d" % len(ilegiveis))
print("  recuperados pelo pipeline: %d" % pipe_recupera)
print("  recuperados pelo v7      : %d" % v7_recupera)

if v7_recupera > pipe_recupera:
    print()
    print("  CONCLUSAO: o modulo v7 recupera %d casos que o detector inline"
          % (v7_recupera - pipe_recupera))
    print("  do pipeline perde. Vale trocar a chamada no pipeline para usar")
    print("  instituicao_detect, em vez de _ins_detectar.")

if ausentes:
    print()
    print("  AUSENTES (vinculo quebrado, nao deteccao):")
    for a in ausentes:
        print("    %s" % a)
if ilegiveis:
    print()
    print("  ILEGIVEIS (OCR nao produziu texto):")
    for i in ilegiveis:
        print("    %s" % i)

print()
print("fim. nada foi alterado.")
