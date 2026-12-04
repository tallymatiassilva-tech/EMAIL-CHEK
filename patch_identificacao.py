"""Traduz os campos de identificacao da extracao para as colunas da tabela.

O PROBLEMA
    O extrator devolve autenticacao, nosso_numero e id_transacao. A tabela
    tem autenticacao_jadlog, nosso_numero_jadlog, autenticacao_cliente e
    id_transacao_cliente. database.upsert_reembolso filtra campos sem
    coluna homonima, entao os tres eram descartados antes de gravar - e por
    isso as colunas ficam vazias em 942 de 943 remessas.

A TRADUCAO E POR TIPO
    autenticacao existe nos DOIS comprovantes, e cada um vai para uma coluna
    diferente. Mapear por nome de campo jogaria a autenticacao do cliente na
    coluna da Jadlog. Por isso o mapa e indexado por TipoDoc.

O QUE NAO ENTRA
    nome_pagador e beneficiario nao tem coluna. Ficam de fora, como estao.

USO
    python patch_identificacao.py            # valida e mede
    python patch_identificacao.py --aplicar  # grava
"""
import argparse
import ast
import inspect
from pathlib import Path

ALVO = Path("pipeline.py")
BACKUP = Path("pipeline_antes_identificacao.py.bak")

ANCORA_CHAMADA = """    # 4) Gravar
    registro = _montar_registro(remessa, documentos, conferencia)"""

NOVA_CHAMADA = ANCORA_CHAMADA + """

    # Traduz os campos de identificacao da extracao para as colunas da
    # tabela. O upsert descarta campo sem coluna homonima - e e por isso que
    # autenticacao, nosso_numero e id_transacao nunca chegavam ao banco.
    _mapear_identificacao(registro, documentos)"""

ANCORA_MAPA = "MAPA_NOMES_COLUNA = {"

HELPERS = '''# ---------------------------------------------------------------------------
# IDENTIFICACAO DO DOCUMENTO -> COLUNA
#
# O extrator devolve nomes de campo; a tabela usa outros. Sem esta traducao
# o upsert descarta em silencio, porque filtra chaves sem coluna homonima.
#
# A traducao e POR TIPO de documento: "autenticacao" existe no comprovante
# Jadlog e no do cliente, e cada um vai para uma coluna diferente. Um mapa
# por nome de campo jogaria o valor do cliente na coluna da Jadlog.
# ---------------------------------------------------------------------------

MAPA_IDENTIFICACAO = {
    TipoDoc.COMP_JADLOG: {
        "autenticacao": "autenticacao_jadlog",
        "nosso_numero": "nosso_numero_jadlog",
    },
    TipoDoc.COMP_CLIENTE: {
        # O PIX nao tem autenticacao; quando o layout bancario trouxer, vale.
        "autenticacao": "autenticacao_cliente",
        "id_transacao": "id_transacao_cliente",
    },
}


def _mapear_identificacao(registro: dict, documentos: list[dict]) -> dict:
    """Copia os campos de identificacao para as colunas correspondentes.

    Nao sobrescreve valor ja presente no registro e ignora campo vazio.
    Devolve o proprio registro, para uso em encadeamento.
    """
    for doc in documentos or []:
        mapa = MAPA_IDENTIFICACAO.get(doc.get("tipo"))
        if not mapa:
            continue
        for campo, coluna in mapa.items():
            valor = doc.get(campo)
            if not valor:
                continue
            if registro.get(coluna):
                continue
            registro[coluna] = valor
            log.debug(
                "Identificacao %s: %s = %.40s",
                doc.get("tipo"), coluna, str(valor),
            )
    return registro


'''


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pipeline.py nao esta nesta pasta.")
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_mapear_identificacao" in src:
        print("ja aplicado: pipeline.py tem _mapear_identificacao")
        return False

    for exigido, motivo in (
        ("from config import", "import de config ausente"),
        ("TipoDoc", "TipoDoc ausente"),
        ("db.upsert_reembolso", "upsert_reembolso ausente"),
    ):
        if exigido not in src:
            raise SystemExit("ABORTADO: " + motivo)

    if src.count(ANCORA_CHAMADA) != 1:
        raise SystemExit("ABORTADO: ancora '# 4) Gravar' nao e unica (%d)"
                         % src.count(ANCORA_CHAMADA))
    if src.count(ANCORA_MAPA) != 1:
        raise SystemExit("ABORTADO: ancora MAPA_NOMES_COLUNA nao e unica (%d)"
                         % src.count(ANCORA_MAPA))

    src = src.replace(ANCORA_CHAMADA, NOVA_CHAMADA, 1)
    i = src.index(ANCORA_MAPA)
    src = src[:i] + HELPERS + src[i:]

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pipeline.py gravado | backup:", BACKUP)
    return True


def medir():
    import database as db
    import pipeline

    print("=" * 78)
    print("1. _montar_registro HOJE")
    print("=" * 78)
    fn = getattr(pipeline, "_montar_registro", None)
    if fn is None:
        print("  NAO EXISTE")
    else:
        fonte = inspect.getsource(fn)
        print("  %d linha(s)" % len(fonte.splitlines()))
        for i, linha in enumerate(fonte.splitlines(), 1):
            b = linha.rstrip()
            if b.strip() and not b.strip().startswith("#"):
                print("  %3d | %s" % (i, b[:84]))

    print()
    print("=" * 78)
    print("2. ANCORAS")
    print("=" * 78)
    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
    print("  '# 4) Gravar':", src.count(ANCORA_CHAMADA))
    print("  'MAPA_NOMES_COLUNA = {':", src.count(ANCORA_MAPA))
    print("  ja tem _mapear_identificacao:", "_mapear_identificacao" in src)

    print()
    print("=" * 78)
    print("3. O QUE O REGISTRO LEVA HOJE")
    print("=" * 78)
    for remessa in ("18170500879259", "18170500877761"):
        reg = db.buscar_por_remessa(remessa) or {}
        print("  %s" % remessa)
        for col in ("autenticacao_cliente", "id_transacao_cliente",
                    "autenticacao_jadlog", "nosso_numero_jadlog"):
            print("    %-24s %r" % (col, reg.get(col)))

    print()
    print("=" * 78)
    print("4. O DOCUMENTO TRAZ OS CAMPOS?")
    print("=" * 78)
    from config import PASTA_ANEXOS_PADRAO
    import pdf_reader
    for remessa, chave, tipo in (
        ("18170500877761", "caminho_comp_cliente", TipoDoc.COMP_CLIENTE),
        ("18170500879259", "caminho_comp_jadlog", TipoDoc.COMP_JADLOG),
    ):
        reg = db.buscar_por_remessa(remessa) or {}
        caminho = reg.get(chave)
        if not caminho:
            print("  %-18s %-18s sem caminho" % (remessa, tipo))
            continue
        arq = Path(str(caminho))
        if not arq.is_file():
            arq = Path(PASTA_ANEXOS_PADRAO) / remessa / arq.name
        if not arq.is_file():
            print("  %-18s %-18s arquivo ausente" % (remessa, tipo))
            continue
        d = pdf_reader.extrair_por_tipo(arq, tipo)
        print("  %-18s %-18s autenticacao=%s id_transacao=%s nosso_numero=%s"
              % (remessa, tipo,
                 str(d.get("autenticacao"))[:18],
                 str(d.get("id_transacao"))[:38],
                 str(d.get("nosso_numero"))[:20]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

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
    print()
    print("Confira:")
    print("  python -c \"import pipeline; print(hasattr(pipeline, '_mapear_identificacao'))\"")


if __name__ == "__main__":
    main()
