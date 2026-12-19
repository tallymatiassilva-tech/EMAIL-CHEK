"""Leitura do layout "Entre contas correntes BB" - versao com ancora exata.

O QUE MUDOU DA VERSAO ANTERIOR
    A insercao dos sinais no classificador andava ate o fim do bloco por
    virgula, o que podia cair no lugar errado. Agora ancora na linha exata
    do sinal "pix enviado" e herda a indentacao dela.

DEFEITOS QUE O TESTE REVELOU E AQUI ESTAO CORRIGIDOS
    1. nome_pagador vinha None: o valor esta na LINHA SEGUINTE ao rotulo
       "Nome". _nome_no_bloco desce uma linha.
    2. O fallback de CNPJ lia o codigo da transacao ("33126131413302"
       dentro de "G3312613141330221"). Neste layout cnpj_pagador fica
       vazio de proposito.

ATENCAO AO SENTIDO DO PAGAMENTO
    Aqui o cliente (MARLON BONILHA) e o Debitado e a JADLOG e o Creditado.
    Se a logica de direcao do classificador rotear por "quem e Jadlog",
    pode cair em COMPROVANTE_JADLOG. A conferencia no fim do script pega
    isso: se nao vier COMPROVANTE_REEMBOLSO, reverte os dois arquivos.

USO
    python patch_contas_v2.py            # valida sem gravar
    python patch_contas_v2.py --aplicar  # grava e confere
"""
import argparse
import ast
import re
import subprocess
from pathlib import Path

CLASSIF = Path("document_classifier.py")
READER = Path("pdf_reader.py")
BKP_C = Path("document_classifier_antes_contas.py.bak")
BKP_R = Path("pdf_reader_antes_contas.py.bak")

SINAIS = [
    '"entre contas correntes bb": 50,',
    '"entre contas correntes": 45,',
    '"transacao efetuada com sucesso": 30,',
    '"transação efetuada com sucesso": 30,',
]

ANCORA_ROTA = '''    texto = _corrigir_moeda_ocr(texto)
    campos = {}
'''

NOVA_ROTA = '''    texto = _corrigir_moeda_ocr(texto)

    # Transferencia entre contas correntes do BB: o cliente debita e a
    # Jadlog recebe. Layout proprio - ver _extrair_entre_contas_bb.
    if re.search(r"entre\\s+contas\\s+correntes", texto, re.I):
        return _extrair_entre_contas_bb(texto, rotulo_log)

    campos = {}
'''

ANCORA_DEF = "def _extrair_comprovante_cliente(texto: str, rotulo_log: dict) -> dict:"

NOVAS_FUNCOES = '''def _nome_no_bloco(linhas: list, rotulo: str) -> str | None:
    """Nome do bloco "Debitado" ou "Creditado".

    O layout imprime o rotulo "Nome" numa linha e o valor na seguinte.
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
    O rotulo "Data" traz "Nesta data" - a data real esta no carimbo.

    NAO existe CNPJ neste layout. Nenhum fallback de CNPJ roda aqui: o
    codigo da transacao tem 16 digitos e a regex de CNPJ casaria um pedaco
    dele, gravando numero falso em cnpj_pagador.
    """
    campos = {}
    rotulo_log["_formato"] = "ENTRE_CONTAS_BB"
    linhas = [l.strip() for l in texto.splitlines()]

    campos["valor_reembolso"] = _buscar_valor_por_rotulo(
        texto, (r"^v{1,3}alor\\b",) + ROTULOS_VALOR_CLIENTE,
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
    if "entre contas correntes" in src:
        raise SystemExit("ABORTADO: sinais ja existem no classificador")
    linhas = src.split("\n")
    alvo = None
    for i, l in enumerate(linhas):
        if re.match(r'^\s*"pix enviado"\s*:\s*\d+\s*,\s*$', l):
            if alvo is not None:
                raise SystemExit("ABORTADO: sinal 'pix enviado' aparece 2+ vezes")
            alvo = i
    if alvo is None:
        raise SystemExit("ABORTADO: nao achei a linha exata de 'pix enviado'")
    indent = re.match(r"^(\s*)", linhas[alvo]).group(1)
    novas = [indent + s for s in SINAIS]
    return "\n".join(linhas[: alvo + 1] + novas + linhas[alvo + 1:])


def patch_reader(src: str) -> str:
    if "_extrair_entre_contas_bb" in src:
        raise SystemExit("ABORTADO: pdf_reader ja tem a rota ENTRE_CONTAS_BB")
    for trecho, nome in ((ANCORA_ROTA, "rota"), (ANCORA_DEF, "def cliente")):
        n = src.count(trecho)
        if n != 1:
            raise SystemExit("ABORTADO: %s aparece %d vez(es)" % (nome, n))
    src = src.replace(ANCORA_ROTA, NOVA_ROTA, 1)
    i = src.index(ANCORA_DEF)
    return src[:i] + NOVAS_FUNCOES + src[i:]


def aplicar():
    raw_c, raw_r = CLASSIF.read_bytes(), READER.read_bytes()
    crlf_c, crlf_r = b"\r\n" in raw_c, b"\r\n" in raw_r
    novo_c = patch_classificador(
        raw_c.decode("utf-8-sig").replace("\r\n", "\n"))
    novo_r = patch_reader(
        raw_r.decode("utf-8-sig").replace("\r\n", "\n"))

    for nome, novo in (("document_classifier.py", novo_c), ("pdf_reader.py", novo_r)):
        try:
            ast.parse(novo)
        except SyntaxError as e:
            raise SystemExit("ABORTADO: sintaxe invalida em %s: %s" % (nome, e))

    if not BKP_C.exists():
        BKP_C.write_bytes(raw_c)
    if not BKP_R.exists():
        BKP_R.write_bytes(raw_r)
    CLASSIF.write_bytes(novo_c.replace("\n", "\r\n" if crlf_c else "\n").encode("utf-8"))
    READER.write_bytes(novo_r.replace("\n", "\r\n" if crlf_r else "\n").encode("utf-8"))
    print("gravado | backups:", BKP_C.name, BKP_R.name)

    teste = (
        "import glob, document_classifier as d, pdf_reader as p\n"
        "from config import PASTA_ANEXOS_PADRAO, TipoDoc\n"
        "a = glob.glob(str(PASTA_ANEXOS_PADRAO) + '/*/jadlog81826112026 (1).pdf')[0]\n"
        "t, s = d.classificar(a)\n"
        "print('classificacao:', t, s)\n"
        "if t != TipoDoc.COMP_CLIENTE:\n"
        "    raise SystemExit('FALHOU: veio ' + str(t))\n"
        "r = p.extrair_por_tipo(a, TipoDoc.COMP_CLIENTE)\n"
        "for k in ('valor_reembolso','data_reembolso','nome_pagador',"
        "'autenticacao','cnpj_pagador'):\n"
        "    print('  %-18s %r' % (k, r.get(k)))\n"
        "print('  confianca         ', r.get('confianca'),"
        "'| completo', r.get('completo'))\n"
    )
    print("\nconferindo...")
    res = subprocess.run(["python", "-c", teste], capture_output=True, text=True)
    print(res.stdout.strip() or res.stderr.strip()[-900:])
    if res.returncode != 0:
        CLASSIF.write_bytes(raw_c)
        READER.write_bytes(raw_r)
        raise SystemExit("\nrevertido: a conferencia nao passou")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    src_c = CLASSIF.read_text(encoding="utf-8-sig", errors="ignore")
    src_r = READER.read_text(encoding="utf-8-sig", errors="ignore")
    print("classificador com sinais :", "entre contas correntes" in src_c)
    print("reader com rota          :", "_extrair_entre_contas_bb" in src_r)
    print("linha ancora unica       :",
          len(re.findall(r'(?m)^\s*"pix enviado"\s*:\s*\d+\s*,\s*$', src_c)))
    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
