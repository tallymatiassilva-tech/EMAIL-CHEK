"""Traduz os campos de identificacao da extracao para as colunas da tabela.

O PROBLEMA
    _montar_registro copia campo por campo e nao inclui autenticacao,
    nosso_numero nem id_transacao. O upsert descarta chave sem coluna
    homonima, entao os tres nunca chegavam ao banco - e por isso as colunas
    ficam vazias em 942 de 943 remessas.

A ESTRUTURA REAL
    Os campos ficam em doc["campos"], nao no nivel de doc. Ler doc.get(campo)
    devolveria None sempre - falha silenciosa.

A TRADUCAO E POR TIPO
    autenticacao existe nos DOIS comprovantes e cada um vai para uma coluna
    diferente. Mapear por nome de campo jogaria a autenticacao do cliente na
    coluna da Jadlog.

O QUE NAO ENTRA
    nome_pagador e beneficiario nao tem coluna. Ficam de fora.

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
    # tabela. O upsert descarta chave sem coluna homonima - e por isso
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
#
# Os campos vivem em doc["campos"], nao no nivel de doc.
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
        campos = doc.get("campos") or {}
        for campo, coluna in mapa.items():
            valor = campos.get(campo)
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
    from config import PASTA_ANEXOS_PADRAO, TipoDoc
    import database as db
    import pipeline
    import pdf_reader

    print("=" * 78)
    print("1. ESTRUTURA DO DOCUMENTO")
    print("=" * 78)
    for remessa, chave, tipo in (
        ("18170500877761", "caminho_comp_cliente", TipoDoc.COMP_CLIENTE),
        ("18170500879259", "caminho_comp_jadlog", TipoDoc.COMP_JADLOG),
    ):
        try:
            reg = db.buscar_por_remessa(remessa) or {}
            caminho = reg.get(chave)
            if not caminho:
                print("  %-18s %-18s sem caminho gravado" % (remessa, tipo))
                continue
            arq = Path(str(caminho))
            if not arq.is_file():
                arq = Path(PASTA_ANEXOS_PADRAO) / remessa / arq.name
            if not arq.is_file():
                print("  %-18s %-18s arquivo ausente" % (remessa, tipo))
                continue
            d = pdf_reader.extrair_por_tipo(arq, tipo)
            print("  %-18s %-18s" % (remessa, tipo))
            print("     autenticacao : %r" % d.get("autenticacao"))
            print("     id_transacao : %r" % d.get("id_transacao"))
            print("     nosso_numero : %r" % d.get("nosso_numero"))
        except Exception as e:
            print("  %-18s %-18s erro: %s" % (remessa, tipo, e))

    print()
    print("=" * 78)
    print("2. O QUE O REGISTRO LEVA HOJE")
    print("=" * 78)
    for remessa in ("18170500879259", "18170500877761"):
        try:
            reg = db.buscar_por_remessa(remessa) or {}
        except Exception as e:
            print("  %s: erro %s" % (remessa, e))
            continue
        print("  %s" % remessa)
        for col in ("autenticacao_cliente", "id_transacao_cliente",
                    "autenticacao_jadlog", "nosso_numero_jadlog"):
            print("    %-24s %r" % (col, reg.get(col)))

    print()
    print("=" * 78)
    print("3. ANCORAS E ASSINATURA")
    print("=" * 78)
    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
    print("  '# 4) Gravar':", src.count(ANCORA_CHAMADA))
    print("  'MAPA_NOMES_COLUNA = {':", src.count(ANCORA_MAPA))
    print("  ja tem _mapear_identificacao:", "_mapear_identificacao" in src)
    try:
        print("  _montar_registro tem 'campos':",
              '["campos"]' in inspect.getsource(pipeline._montar_registro))
    except Exception as e:
        print("  sem fonte de _montar_registro:", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    try:
        medir()
    except Exception as e:
        print("  medicao interrompida:", e)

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
