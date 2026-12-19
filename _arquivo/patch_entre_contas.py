"""Leitura do layout "Entre contas correntes BB".

DEFEITOS QUE O TESTE REVELOU
    1. nome_pagador vinha None: o valor esta na LINHA SEGUINTE ao rotulo
       "Nome". A regra exigia mesma linha.
    2. O fallback de CNPJ lia o codigo da transacao: a regex de CNPJ casou
       "33126131413302" dentro de "G3312613141330221". Neste layout nao
       existe CNPJ e o fallback gravaria numero falso.

O QUE ESTE PATCH FAZ
    A. document_classifier: sinais que reconhecem o layout.
    B. pdf_reader: rota propria, sem fallback de CNPJ.

O script CONFERE o resultado depois de gravar. Se classificar() nao
devolver COMPROVANTE_REEMBOLSO, restaura o backup sozinho.

USO
    python patch_entre_contas.py            # valida sem gravar
    python patch_entre_contas.py --aplicar  # grava e confere
"""
import argparse
import ast
import subprocess
from pathlib import Path

CLASSIF = Path("document_classifier.py")
READER = Path("pdf_reader.py")
BKP_C = Path("document_classifier_antes_contas.py.bak")
BKP_R = Path("pdf_reader_antes_contas.py.bak")

SINAIS = '''    "entre contas correntes bb": 50,
    "entre contas correntes": 45,
    "transacao efetuada com sucesso": 30,
    "transação efetuada com sucesso": 30,
'''

ANCORA_ROTA = '''    texto = _corrigir_moeda_ocr(texto)
    campos = {}
'''

NOVA_ROTA = '''    texto = _corrigir_moeda_ocr(texto)

    # Transferencia entre contas do BB: debito na conta do cliente, sem PIX
    # e sem boleto. Layout proprio - ver _extrair_entre_contas_bb.
    if re.search(r"entre\\s+contas\\s+correntes", texto, re.I):
        return _extrair_entre_contas_bb(texto, rotulo_log)

    campos = {}
'''

ANCORA_DEF = "def _extrair_comprovante_cliente(texto: str, rotulo_log: dict) -> dict:"

NOVAS_FUNCOES = '''def _nome_no_bloco(linhas: list, rotulo: str) -> str | None:
    """Nome do bloco "Debitado" ou "Creditado".

    O layout imprime o rotulo "Nome" numa linha e o valor na seguinte.
    Aceita ate 3 linhas de distancia e descarta o que for rotulo seguinte.
    """
    for i, linha in enumerate(linhas):
        if not re.search(r"\\b%s\\b" % re.escape(rotulo), linha, re.I):
            continue
        for j in range(i + 1, min(i + 4, len(linhas))):
            if not re.match(r"^nome\\b", linhas[j], re.I):
                continue
            for k in range(j + 1, min(j + 3, len(linhas))):
                candidato = linhas[k].strip()
                if not candidato:
                    continue
                if re.match(r"^(ag[êe]ncia|conta|cpf|cnpj|valor)\\b",
                            candidato, re.I):
                    continue
                return candidato[:120]
        return None
    return None


def _extrair_entre_contas_bb(texto: str, rotulo_log: dict) -> dict:
    """Comprovante de transferencia entre contas correntes do BB.

    Cabecalho: codigo da transacao e carimbo dd/mm/aaaa hh:mm:ss.
    Bloco Debitado: quem pagou. Bloco Creditado: quem recebeu.
    O rotulo "Data" traz a expressao "Nesta data" - a data real esta no
    carimbo do cabecalho.

    NAO existe CNPJ neste layout. Nenhum fallback de CNPJ roda aqui: o
    codigo da transacao tem 16 digitos e a regex de CNPJ casaria um pedaco
    dele, gravando numero falso em cnpj_pagador.
    """
    campos = {}
    rotulo_log["_formato"] = "ENTRE_CONTAS_BB"
    linhas = [l.strip() for l in texto.splitlines()]

    campos["valor_reembolso"] = _buscar_valor_por_rotulo(
        texto, (r"^v{1,3}alor\\b", r"valor") + ROTULOS_VALOR_CLIENTE,
        rotulo_log, "valor_reembolso",
    )
    if campos["valor_reembolso"] is None:
        campos["valor_reembolso"] = _maior_valor_seguro(
            texto, rotulo_log, "valor_reembolso"
        )

    campos["data_reembolso"] = None
    achado = re.search(r"\\b(\\d{2}/\\d{2}/\\d{4})\\s+\\d{2}:\\d{2}:\\d{2}\\b", texto)
    if achado:
        campos["data_reembolso"] = achado.group(1)
        rotulo_log["data_reembolso"] = "carimbo:cabecalho"

    campos["nome_pagador"] = _nome_no_bloco(linhas, "debitado")
    if campos["nome_pagador"]:
        rotulo_log["nome_pagador"] = "bloco:debitado|linha_seguinte"

    # Vazio de proposito: este layout nao identifica o cliente por CNPJ.
    campos["cnpj_pagador"] = None

    campos["autenticacao"] = None
    achado = re.search(r"^\\s*([A-Z]\\d{10,})\\s*$", texto, re.M)
    if achado:
        campos["autenticacao"] = achado.group(1)
        rotulo_log["autenticacao"] = "cabecalho:codigo_transacao"

    return campos


'''


def patch_classificador(src: str) -> str:
    linhas = src.split("\n")
    alvo = None
    for i, l in enumerate(linhas):
        if '"pix enviado"' in l:
            alvo = i
            break
    if alvo is None:
        raise SystemExit("ABORTADO: nao achei o dicionario de sinais")

    # Insere depois do bloco de sinais do cliente
    fim = alvo
    for j in range(alvo, min(alvo + 12, len(linhas))):
        if linhas[j].strip().endswith(","):
            fim = j
    if any("entre contas correntes" in l for l in linhas):
        raise SystemExit("ABORTADO: sinais ja existem no classificador")

    novas = linhas[: fim + 1] + SINAIS.rstrip("\n").split("\n") + linhas[fim + 1:]
    return "\n".join(novas)


def patch_reader(src: str) -> str:
    if "_extrair_entre_contas_bb" in src:
        raise SystemExit("ABORTADO: pdf_reader ja tem a rota ENTRE_CONTAS_BB")
    if src.count(ANCORA_ROTA) != 1:
        raise SystemExit(
            "ABORTADO: ancora da rota aparece %d vez(es)" % src.count(ANCORA_ROTA)
        )
    if src.count(ANCORA_DEF) != 1:
        raise SystemExit(
            "ABORTADO: def _extrair_comprovante_cliente aparece %d vez(es)"
            % src.count(ANCORA_DEF)
        )
    src = src.replace(ANCORA_ROTA, NOVA_ROTA, 1)
    i = src.index(ANCORA_DEF)
    return src[:i] + NOVAS_FUNCOES + src[i:]


def aplicar():
    raw_c = CLASSIF.read_bytes()
    raw_r = READER.read_bytes()
    crlf_c = b"\r\n" in raw_c
    crlf_r = b"\r\n" in raw_r
    src_c = raw_c.decode("utf-8-sig").replace("\r\n", "\n")
    src_r = raw_r.decode("utf-8-sig").replace("\r\n", "\n")

    novo_c = patch_classificador(src_c)
    novo_r = patch_reader(src_r)

    for nome, novo in (("document_classifier.py", novo_c), ("pdf_reader.py", novo_r)):
        try:
            ast.parse(novo)
        except SyntaxError as e:
            raise SystemExit("ABORTADO: sintaxe invalida em %s: %s" % (nome, e))

    if not BKP_C.exists():
        BKP_C.write_bytes(raw_c)
    if not BKP_R.exists():
        BKP_R.write_bytes(raw_r)
    CLASSIF.write_bytes(
        novo_c.replace("\n", "\r\n" if crlf_c else "\n").encode("utf-8"))
    READER.write_bytes(
        novo_r.replace("\n", "\r\n" if crlf_r else "\n").encode("utf-8"))
    print("gravado | backups:", BKP_C.name, BKP_R.name)

    teste = (
        "import glob, document_classifier as d, pdf_reader as p\n"
        "from config import PASTA_ANEXOS_PADRAO, TipoDoc\n"
        "a = glob.glob(str(PASTA_ANEXOS_PADRAO) + '/*/jadlog81826112026 (1).pdf')[0]\n"
        "t, s = d.classificar(a)\n"
        "print('classificacao:', t, s)\n"
        "if t != TipoDoc.COMP_CLIENTE:\n"
        "    raise SystemExit('FALHOU: classificador nao reconheceu')\n"
        "r = p.extrair_por_tipo(a, TipoDoc.COMP_CLIENTE)\n"
        "for k in ('valor_reembolso','data_reembolso','nome_pagador','autenticacao','cnpj_pagador'):\n"
        "    print('  %-18s %r' % (k, r.get(k)))\n"
        "print('  confianca         ', r.get('confianca'), '| completo', r.get('completo'))\n"
    )
    print("\nconferindo...")
    res = subprocess.run(["python", "-c", teste], capture_output=True, text=True)
    print(res.stdout.strip() or res.stderr.strip()[-800:])
    if res.returncode != 0:
        CLASSIF.write_bytes(raw_c)
        READER.write_bytes(raw_r)
        raise SystemExit("\nrevertido: o patch nao passou na conferencia")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    print("classificador tem sinais novos :",
          "entre contas correntes" in CLASSIF.read_text(encoding="utf-8-sig",
                                                        errors="ignore"))
    print("reader tem rota ENTRE_CONTAS   :",
          "_extrair_entre_contas_bb" in READER.read_text(encoding="utf-8-sig",
                                                         errors="ignore"))
    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
