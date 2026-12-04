"""Parser de ID da transacao do PIX + descoberta do mapeamento para a coluna.

PARTE 1 - DESCOBERTA
    autenticacao e nosso_numero ja sao extraidos (o log comprova), mas as
    colunas autenticacao_jadlog / nosso_numero_jadlog estao vazias em 942
    de 943 remessas. A extracao funciona; a gravacao nao. Este bloco mostra
    onde os campos deveriam virar coluna.

PARTE 2 - PATCH NO pdf_reader
    Acrescenta _buscar_id_transacao e chama em _extrair_comprovante_cliente.
    Le "ID da transacao:" e aceita o UUID na mesma linha ou ate duas depois.
    Nao mexe em autenticacao: o PIX nao tem esse campo.

O QUE ESTE PATCH NAO RESOLVE
    Nada chega a coluna id_transacao_cliente sem o mapeamento da parte 1.
    Depois de aplicar, o log mostra o campo extraido, e a coluna continua
    vazia. A segunda parte depende do que a parte 1 revelar.

USO
    python patch_id_transacao.py            # descobre e mede
    python patch_id_transacao.py --aplicar  # grava
"""
import argparse
import ast
import re
from pathlib import Path

ALVO = Path("pdf_reader.py")
BACKUP = Path("pdf_reader_antes_idtransacao.py.bak")

ANCORA_FN = "def _extrair_comprovante_cliente(texto: str, rotulo_log: dict) -> dict:"

ANCORA_CAMPOS = '''    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)
    campos["autenticacao"] = _buscar_autenticacao(texto, rotulo_log)'''

NOVOS_CAMPOS = ANCORA_CAMPOS + '''
    # PIX nao tem autenticacao: o identificador dele e o ID da transacao.
    campos["id_transacao"] = _buscar_id_transacao(texto, rotulo_log)'''

HELPERS = r'''
# ---------------------------------------------------------------------------
# ID DA TRANSAÇÃO (PIX)
#
# O comprovante do PIX não tem campo de autenticação — não existe a palavra
# no documento. O identificador único dele é o "ID da transação", impresso
# com o rótulo e o valor em linhas separadas:
#
#     ID da transação:
#     74ad4f86-ecbd-4483-9ac1-18b9cc966bcc
#
# Aceita o UUID na mesma linha do rótulo ou até duas linhas depois. Sem UUID
# válido devolve None e o campo fica NAO_LIDO, como já era.
# ---------------------------------------------------------------------------

_RE_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


def _buscar_id_transacao(texto: str, rotulo_log: dict) -> str | None:
    """Procura o ID da transação do comprovante PIX."""
    linhas = (texto or "").splitlines()
    for i, linha in enumerate(linhas):
        if not re.search(r"id\s*(?:da)?\s*transa", linha, re.IGNORECASE):
            continue
        for j in range(i, min(len(linhas), i + 3)):
            achado = _RE_UUID.search(linhas[j])
            if achado:
                rotulo_log["id_transacao"] = "rotulo:id_transacao"
                return achado.group(0).lower()
    return None


'''

COLUNAS = ("autenticacao_cliente", "id_transacao_cliente",
           "autenticacao_jadlog", "nosso_numero_jadlog")

ARQUIVOS = ("pdf_reader.py", "pipeline.py", "persistence.py",
            "export_excel.py", "database.py")


def descobrir():
    print("=" * 78)
    print("1. ONDE OS CAMPOS VIRAM COLUNA")
    print("=" * 78)

    for nome in ARQUIVOS:
        arq = Path(nome)
        if not arq.is_file():
            continue
        linhas = arq.read_text(
            encoding="utf-8-sig", errors="ignore"
        ).splitlines()
        achados = []
        for i, linha in enumerate(linhas, 1):
            b = linha.strip()
            if b.startswith("#"):
                continue
            if any(c in b for c in COLUNAS):
                achados.append((i, b))
        if not achados:
            continue
        print()
        print("  %s:" % nome)
        for i, b in achados[:14]:
            print("    L%-5d %s" % (i, b[:88]))
        if len(achados) > 14:
            print("    ... e mais", len(achados) - 14)

    print()
    print("-" * 78)
    print("  FUNCAO QUE GRAVA O REGISTRO")
    print("-" * 78)
    try:
        import inspect
        import persistence
        for nome in ("salvar_resultado", "salvar_quitacao_agrupada"):
            fn = getattr(persistence, nome, None)
            if fn is None:
                print("  persistence.%s: NAO EXISTE" % nome)
                continue
            fonte = inspect.getsource(fn)
            print("  persistence.%s: %d linha(s)" % (nome, len(fonte.splitlines())))
            for i, linha in enumerate(fonte.splitlines(), 1):
                b = linha.strip()
                if not b or b.startswith("#"):
                    continue
                if re.search(r"autentic|nosso|transac|_jadlog|\bcampos\b|"
                             r"MAPA|UPDATE|INSERT", b, re.I):
                    print("    %3d | %s" % (i, b[:86]))
    except Exception as e:
        print("  falha ao inspecionar persistence:", e)


def extrair_id_teste(texto):
    """Copia da regra, para medir antes de aplicar."""
    linhas = (texto or "").splitlines()
    for i, linha in enumerate(linhas):
        if not re.search(r"id\s*(?:da)?\s*transa", linha, re.IGNORECASE):
            continue
        for j in range(i, min(len(linhas), i + 3)):
            achado = re.search(
                r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
                linhas[j],
            )
            if achado:
                return achado.group(0).lower()
    return None


def medir():
    import config
    import database as db
    from config import PASTA_ANEXOS_PADRAO

    print()
    print("=" * 78)
    print("2. A REGRA NO COMPROVANTE PIX")
    print("=" * 78)

    casos = [
        ("18170500879259", "caminho_comp_cliente"),
        ("18170500879431", "caminho_comp_cliente"),
        ("18170500877761", "caminho_comp_cliente"),
    ]
    for remessa, chave in casos:
        reg = db.buscar_por_remessa(remessa) or {}
        caminho = reg.get(chave)
        if not caminho:
            print("  %-18s sem caminho gravado" % remessa)
            continue
        arq = None
        for c in (Path(str(caminho)), Path.cwd() / str(caminho),
                  Path(PASTA_ANEXOS_PADRAO) / remessa / Path(str(caminho)).name):
            if c.is_file():
                arq = c
                break
        if arq is None:
            print("  %-18s arquivo nao localizado" % remessa)
            continue
        try:
            import fitz
            doc = fitz.open(str(arq))
            texto = "\n".join(pg.get_text() for pg in doc)
            doc.close()
        except Exception as e:
            print("  %-18s falha ao ler: %s" % (remessa, e))
            continue
        if len(texto.strip()) < getattr(config, "OCR_MIN_CHARS_PDF", 80):
            print("  %-18s texto insuficiente (%d chars)" % (remessa, len(texto)))
            continue
        valor = extrair_id_teste(texto)
        print("  %-18s %-24s %s"
              % (remessa, arq.name[:24], valor or "NAO ENCONTRADO"))

    print()
    print("  (autenticacao_cliente fica vazia no PIX, por decisao)")


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pdf_reader.py nao esta nesta pasta.")
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_buscar_id_transacao" in src:
        print("ja aplicado: pdf_reader.py tem _buscar_id_transacao")
        return False
    if "import re" not in src:
        raise SystemExit("ABORTADO: import re ausente")
    if src.count(ANCORA_FN) != 1:
        raise SystemExit("ABORTADO: ancora de _extrair_comprovante_cliente (%d)"
                         % src.count(ANCORA_FN))
    if src.count(ANCORA_CAMPOS) != 1:
        raise SystemExit("ABORTADO: ancora do bloco nome/autenticacao (%d)"
                         % src.count(ANCORA_CAMPOS))

    i = src.index(ANCORA_FN)
    src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]
    src = src.replace(ANCORA_CAMPOS, NOVOS_CAMPOS, 1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pdf_reader.py gravado | backup:", BACKUP)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    descobrir()
    medir()

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar.")
        return

    print()
    print("=" * 78)
    print("PATCH")
    print("=" * 78)
    aplicar()


if __name__ == "__main__":
    main()
