"""Traduz campos de identificacao para as colunas da tabela.

POR QUE ESTE SCRIPT SUBSTITUI O ANTERIOR
    A v1 lia doc.get(campo) em vez de doc["campos"].get(campo). Como o
    pipeline guarda os campos aninhados, devolveria None sempre - falha
    silenciosa, sem erro no log. Esta versao le a estrutura real.

O QUE FAZ
    Insere MAPA_IDENTIFICACAO e _mapear_identificacao antes de
    MAPA_NOMES_COLUNA, e chama o helper logo apos _montar_registro,
    antes do upsert.

    MAPA_IDENTIFICACAO e indexado por TipoDoc: "autenticacao" existe nos
    dois comprovantes e cada um vai para uma coluna diferente. Mapear por
    nome de campo jogaria a autenticacao do cliente na coluna da Jadlog.

USO
    python patch_ident_v3.py            # valida sem gravar
    python patch_ident_v3.py --aplicar  # grava
"""
import argparse
import ast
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
# _montar_registro copia campo por campo e nao inclui autenticacao,
# nosso_numero nem id_transacao. O upsert descarta chave sem coluna
# homonima, entao os tres nunca chegavam ao banco.
#
# A traducao e POR TIPO de documento: "autenticacao" existe no comprovante
# Jadlog e no do cliente, e cada um vai para uma coluna diferente.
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
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_mapear_identificacao" in src:
        print("ja aplicado")
        return False
    if "TipoDoc" not in src or "db.upsert_reembolso" not in src:
        raise SystemExit("ABORTADO: imports esperados ausentes")
    if src.count(ANCORA_CHAMADA) != 1:
        raise SystemExit("ABORTADO: ancora do bloco Gravar (%d)"
                         % src.count(ANCORA_CHAMADA))
    if src.count(ANCORA_MAPA) != 1:
        raise SystemExit("ABORTADO: ancora MAPA_NOMES_COLUNA (%d)"
                         % src.count(ANCORA_MAPA))

    src = src.replace(ANCORA_CHAMADA, NOVA_CHAMADA, 1)
    i = src.index(ANCORA_MAPA)
    src = src[:i] + HELPERS + src[i:]

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida: %s" % e)

    if not BACKUP.exists():
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pipeline.py gravado | backup:", BACKUP)
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
    print("ancoras: Gravar=%d  MAPA_NOMES_COLUNA=%d  helper=%s"
          % (src.count(ANCORA_CHAMADA), src.count(ANCORA_MAPA),
             "_mapear_identificacao" in src))
    print("campos aninhados em _montar_registro:",
          '["campos"]' in src)

    if not a.aplicar:
        print("nada gravado. Rode com --aplicar.")
    else:
        aplicar()
