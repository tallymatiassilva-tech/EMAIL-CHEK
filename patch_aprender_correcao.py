"""Faz o app aprender com a correcao manual da tela.

O QUE FAZ
    Ao aplicar correcoes, rele o documento corrigido, procura o valor que
    o usuario digitou e descobre o rotulo vizinho a ele. Com o rotulo em
    maos, chama layout_cache.gravar_layout - que ja sabe fazer o merge por
    hash e ajustar taxa_acerto.

    So aprende o campo cujo valor foi realmente encontrado no texto. Se o
    valor nao estiver la, o campo fica de fora. Nada e inventado.

POR QUE ISSO E SEGURO
    A fonte do aprendizado e a correcao humana. Diferente de _aprender_layout,
    que grava o que a extracao conseguiu (e por isso foi desligado com
    APRENDER_LAYOUT=False), aqui so entra o que uma pessoa confirmou.

O QUE AINDA NAO FAZ
    Grava o layout, mas a extracao ainda nao consulta buscar_layout. Enquanto
    essa ponte nao existir, o conhecimento fica no banco e nao muda leitura.
    O patch nao promete reduzir AGUARDANDO nem INCOMPLETA.

USO
    python patch_aprender_correcao.py             # mede, nao grava
    python patch_aprender_correcao.py --aplicar   # grava
"""
import argparse
import ast
from pathlib import Path

ALVO = Path("pipeline.py")
BACKUP = Path("pipeline_antes_aprender.py.bak")

ANCORA_FN = "def aplicar_correcoes(remessa: str, correcoes: dict) -> dict:"

ANCORA_CHAMADA = '''    log.info(
        "Correções aplicadas em %s: %s | status %s",'''

NOVA_CHAMADA = '''    _aprendido = aprender_com_correcao(remessa, {**atual, **aplicadas}, corrigidos)

    log.info(
        "Correções aplicadas em %s: %s | status %s",'''

ANCORA_RETURN = '''        "faltando": faltando,
    }'''

NOVO_RETURN = '''        "faltando": faltando,
        "layout_aprendido": _aprendido,
    }'''

HELPERS = r'''
# ---------------------------------------------------------------------------
# APRENDIZADO A PARTIR DA CORREÇÃO MANUAL
#
# Diferente de _aprender_layout, que grava o que a extração conseguiu obter,
# aqui a fonte é a correção humana: só entra no acervo o valor que uma
# pessoa confirmou na tela.
#
# O rótulo não vem pronto — a pessoa digitou o valor. Então relemos o
# documento, procuramos o valor no texto e tomamos como rótulo a linha
# acima dele (ou o prefixo da mesma linha). Se o valor não estiver no
# texto, o campo fica de fora: nada é inventado.
# ---------------------------------------------------------------------------

_MAPA_CAMPO_DOC = {
    "valor_guia": ("caminho_guia", TipoDoc.GUIA),
    "data_vencimento": ("caminho_guia", TipoDoc.GUIA),
    "numero_guia": ("caminho_guia", TipoDoc.GUIA),
    "cnpj": ("caminho_guia", TipoDoc.GUIA),
    "valor_pago_jadlog": ("caminho_comp_jadlog", TipoDoc.COMP_JADLOG),
    "data_pagamento_jadlog": ("caminho_comp_jadlog", TipoDoc.COMP_JADLOG),
    "valor_reembolso": ("caminho_comp_cliente", TipoDoc.COMP_CLIENTE),
    "data_reembolso": ("caminho_comp_cliente", TipoDoc.COMP_CLIENTE),
    "cnpj_pagador": ("caminho_comp_cliente", TipoDoc.COMP_CLIENTE),
}


def _variantes_valor(campo: str, valor) -> list[str]:
    """Formas em que o valor pode aparecer impresso no documento."""
    import re

    s = str(valor).strip()
    if not s:
        return []

    # CNPJ / CPF:格式化 nao ajuda, testa com e sem pontuacao
    if "cnpj" in campo:
        digitos = re.sub(r"\D", "", s)
        if not digitos:
            return []
        variantes = [digitos, s]
        if len(digitos) == 14:
            variantes.append(
                "%s.%s.%s/%s-%s" % (
                    digitos[:2], digitos[2:5], digitos[5:8],
                    digitos[8:12], digitos[12:],
                )
            )
        return variantes

    # Data
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)
    if m:
        d, mo, a = m.groups()
        return ["%s%s%s%s%s" % (d, sep, mo, sep, a) for sep in ("/", "-", ".")]

    # Numero
    try:
        n = float(s.replace(".", "").replace(",", "."))
    except (TypeError, ValueError):
        n = None
    if n is not None:
        com_milhar = ("{:,.2f}".format(n)).replace(",", "X").replace(".", ",").replace("X", ".")
        return [
            com_milhar,
            ("%.2f" % n).replace(".", ","),
            "%.2f" % n,
        ]

    return [s] if len(s) >= 4 else []


def _rotulo_do_valor(texto: str, campo: str, valor) -> str | None:
    """Descobre um rotulo utilizavel para o valor corrigido a mao."""
    import re

    linhas = (texto or "").splitlines()
    if not linhas:
        return None

    for variante in _variantes_valor(campo, valor):
        for i, linha in enumerate(linhas):
            if variante not in linha:
                continue

            antes = linha.split(variante)[0]
            antes = re.sub(r"[^\w\s./-]", " ", antes).strip()
            if len(antes) >= 4:
                return "rotulo:%s|mesma_linha" % re.escape(antes)

            if i > 0:
                anterior = linhas[i - 1]
                anterior = re.sub(r"[^\w\s./-]", " ", anterior).strip()
                if 4 <= len(anterior) <= 60:
                    return "rotulo:%s|linha_seguinte" % re.escape(anterior)

    return None


def aprender_com_correcao(remessa: str, atual: dict, corrigidos: dict) -> dict:
    """Grava layout a partir do que o usuario corrigiu na tela.

    Devolve {tipo: [campos aprendidos]}. Dicionario vazio quando nada foi
    encontrado no texto - o que e o caso de valor digitado que nao aparece
    impresso no documento.
    """
    import layout_cache
    from pathlib import Path as _Path
    from pdf_reader import extrair_por_tipo

    aprendidos: dict = {}

    for tipo in (TipoDoc.GUIA, TipoDoc.COMP_JADLOG, TipoDoc.COMP_CLIENTE):
        campos_do_tipo = {
            campo: valor
            for campo, valor in corrigidos.items()
            if _MAPA_CAMPO_DOC.get(campo, (None, None))[1] == tipo
        }
        if not campos_do_tipo:
            continue

        chave = _MAPA_CAMPO_DOC[next(iter(campos_do_tipo))][0]
        caminho = atual.get(chave)
        if not caminho:
            continue

        arquivo = _Path(str(caminho))
        if not arquivo.is_file():
            continue

        try:
            dados = extrair_por_tipo(arquivo, tipo)
        except Exception as e:
            log.warning("Aprender: falha ao reler %s: %s", arquivo.name, e)
            continue

        texto = dados.get("texto") or ""
        if not texto:
            continue

        rotulos = {}
        for campo, valor in campos_do_tipo.items():
            rotulo = _rotulo_do_valor(texto, campo, valor)
            if rotulo:
                rotulos[campo] = rotulo

        if not rotulos:
            log.info(
                "Aprender: nenhum valor corrigido foi encontrado no texto de %s",
                arquivo.name,
            )
            continue

        # Confianca 100: o tipo foi confirmado por uma pessoa, nao inferido.
        layout_cache.gravar_layout(
            tipo,
            texto,
            campos_do_tipo,
            rotulos,
            confianca=100.0,
        )
        aprendidos[tipo] = sorted(rotulos)
        log.info(
            "Aprender: layout de %s atualizado com %s",
            tipo, ", ".join(sorted(rotulos)),
        )

    return aprendidos


'''


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pipeline.py nao esta nesta pasta.")

    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "aprender_com_correcao" in src:
        print("ja aplicado: pipeline.py tem aprender_com_correcao")
        return False

    if src.count(ANCORA_FN) != 1:
        raise SystemExit("ABORTADO: ancora de aplicar_correcoes nao e unica (%d)"
                         % src.count(ANCORA_FN))
    if src.count(ANCORA_CHAMADA) != 1:
        raise SystemExit("ABORTADO: ancora do log de aplicacao nao bate (%d)"
                         % src.count(ANCORA_CHAMADA))
    if src.count(ANCORA_RETURN) != 1:
        raise SystemExit("ABORTADO: ancora do return nao bate (%d)"
                         % src.count(ANCORA_RETURN))

    i = src.index(ANCORA_FN)
    src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]

    src = src.replace(ANCORA_CHAMADA, NOVA_CHAMADA, 1)
    src = src.replace(ANCORA_RETURN, NOVO_RETURN, 1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pipeline.py gravado")
    print("backup:", BACKUP)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    print("=" * 74)
    print("ESTADO ATUAL")
    print("=" * 74)
    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore") if ALVO.is_file() else ""
    print("  aprender_com_correcao presente :", "aprender_com_correcao" in src)
    print("  ancoras encontradas            :",
          src.count(ANCORA_FN), "funcao /",
          src.count(ANCORA_CHAMADA), "log /",
          src.count(ANCORA_RETURN), "return")

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar.")
        return

    print()
    print("=" * 74)
    print("PATCH")
    print("=" * 74)
    aplicar()
    print()
    print("Para conferir depois de corrigir uma remessa:")
    print("  python -c \"import layout_cache as l; [print(x['nome_layout'], x['confirmacoes'], x['taxa_acerto'], x['campos_json'][:80]) for x in l.listar_layouts()]\"")


if __name__ == "__main__":
    main()
