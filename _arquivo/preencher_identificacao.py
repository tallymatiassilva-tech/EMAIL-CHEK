"""Preenche as 4 colunas de identificacao nas remessas ja processadas.

O QUE FAZ
    Para cada remessa, resolve os comprovantes (caminho gravado ou pasta),
    extrai autenticacao / nosso_numero / id_transacao e faz UPDATE apenas
    nas colunas que estao vazias.

O QUE NAO TOCA
    status, score, valores, cnpj_divergente, campos_estado, data_atualizacao.
    Reprocessar em lote ja derrubou 10 remessas conferidas nesta sessao; este
    script nao passa pelo pipeline e nao avalia status nenhum.

RESPEITA CORRECAO MANUAL
    Coluna listada em campos_manuais nao e sobrescrita - vale o que a pessoa
    digitou.

COBERTURA
    Bloco 1 mede quantas remessas tem comprovante acessivel. Sem comprovante
    gravado, tenta a pasta da remessa. Se a pasta nao existir, pula.

USO
    python preencher_identificacao.py             # mede, nao grava
    python preencher_identificacao.py --aplicar   # grava
    python preencher_identificacao.py --aplicar --limite 100
"""
import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

import database as db
import pdf_reader
from config import PASTA_ANEXOS_PADRAO, TipoDoc

COLUNAS = ("autenticacao_cliente", "id_transacao_cliente",
           "autenticacao_jadlog", "nosso_numero_jadlog")

MAPA = {
    TipoDoc.COMP_JADLOG: {
        "autenticacao": "autenticacao_jadlog",
        "nosso_numero": "nosso_numero_jadlog",
    },
    TipoDoc.COMP_CLIENTE: {
        "autenticacao": "autenticacao_cliente",
        "id_transacao": "id_transacao_cliente",
    },
}

CHAVE_CAMINHO = {
    TipoDoc.COMP_JADLOG: "caminho_comp_jadlog",
    TipoDoc.COMP_CLIENTE: "caminho_comp_cliente",
}


def manuais_de(reg):
    try:
        bruto = reg.get("campos_manuais")
        return json.loads(bruto) if bruto else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def localizar(reg, remessa, tipo):
    """Arquivo do comprovante: caminho gravado ou, na falta, a pasta."""
    chave = CHAVE_CAMINHO[tipo]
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
        if not f.is_file() or f.suffix.lower() not in (".pdf", ".png", ".jpg", ".jpeg"):
            continue
        try:
            achado, _ = classificar(f)
        except Exception:
            continue
        if achado == tipo:
            return f
    return None


def coletar(reg, remessa, medir=True):
    """Colunas a preencher nesta remessa."""
    manuais = manuais_de(reg)
    novos = {}
    for tipo, mapa in MAPA.items():
        arquivo = localizar(reg, remessa, tipo)
        if arquivo is None:
            continue
        try:
            dados = pdf_reader.extrair_por_tipo(arquivo, tipo)
        except Exception:
            continue
        campos = {k: v for k, v in dados.items()
                  if k not in ("texto", "_rotulos", "estados")}
        for campo, coluna in mapa.items():
            valor = campos.get(campo)
            if not valor:
                continue
            if reg.get(coluna):
                continue          # ja preenchida
            if coluna in manuais:
                continue          # correcao humana prevalece
            novos[coluna] = valor
    return novos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--limite", type=int, default=0, help="0 = todas")
    a = ap.parse_args()

    registros = db.listar()
    print("=" * 78)
    print("1. COBERTURA")
    print("=" * 78)
    total = len(registros)
    ja = {c: sum(1 for r in registros
                 if r.get(c) not in (None, "")) for c in COLUNAS}
    print("  remessas:", total)
    for c in COLUNAS:
        print("    %-24s preenchidas %4d" % (c, ja[c]))

    print()
    print("=" * 78)
    print("2. PREENCHIMENTO")
    print("=" * 78)

    alvo = registros[: a.limite] if a.limite else registros
    preenchidas = 0
    sem_documento = 0
    por_coluna = {c: 0 for c in COLUNAS}

    for i, reg in enumerate(alvo, 1):
        remessa = reg.get("numero_remessa")
        try:
            novos = coletar(reg, remessa)
        except Exception as e:
            print("  %-18s erro: %s" % (remessa, e))
            continue
        if not novos:
            sem_documento += 1
            continue
        preenchidas += 1
        for c in novos:
            por_coluna[c] += 1
        if preenchidas <= 25 or not a.aplicar:
            print("  %-18s %s" % (remessa, ", ".join(
                "%s=%.18s" % (c, str(v)) for c, v in novos.items())))
        if a.aplicar:
            sets = ",".join("%s=?" % c for c in novos)
            with db.cursor() as cur:
                cur.execute(
                    "UPDATE reembolsos SET %s WHERE numero_remessa=?" % sets,
                    list(novos.values()) + [remessa],
                )

    print()
    print("  remessas avaliadas    :", len(alvo))
    print("  com algo a preencher  :", preenchidas)
    print("  sem documento lido    :", sem_documento)
    for c in COLUNAS:
        print("    %-24s +%d" % (c, por_coluna[c]))

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar.")
    else:
        print()
        print("gravado. Faça backup antes de novas rodadas se quiser.")


if __name__ == "__main__":
    main()
