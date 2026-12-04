"""Patch do layout "Entre contas correntes BB" - v4.

O QUE MUDOU DA v3
    A v3 revertia por um motivo falso: a conferencia rodava com
    subprocess.run(["python", ...]) e esse "python" do PATH nao era o
    mesmo interpretador do .venv, entao faltava rapidfuzz no filho.
    Agora usa sys.executable.

    Tambem separa falha de DEPENDENCIA de falha de CLASSIFICACAO:
      - dependencia ausente -> nao reverte, avisa
      - classificacao errada -> reverte, como antes

USO
    python patch_contas_v4.py            # valida sem gravar
    python patch_contas_v4.py --aplicar  # grava e confere
"""
import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path

CLASSIF = Path("document_classifier.py")
READER = Path("pdf_reader.py")

ANCORA_CLIENTE = '    "pix enviado": 25,'
ANCORA_ANTIGUIA = '    "pix enviado": 30,'

SINAIS_CLIENTE = '''    "entre contas correntes bb": 50,
    "entre contas correntes": 45,
    "transação efetuada com sucesso": 30,
    "transacao efetuada com sucesso": 30,'''

SINAIS_ANTIGUIA = '''    "entre contas correntes": 40,'''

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


def inserir_linhas(src: str, ancora: str, novas: list, rotulo: str) -> str:
    linhas = src.split("\n")
    achados = [i for i, l in enumerate(linhas) if l.rstrip() == ancora]
    if len(achados) != 1:
        raise SystemExit(
            "ABORTADO: ancora de %s casa %d vez(es)" % (rotulo, len(achados)))
    i = achados[0]
    return "\n".join(linhas[: i + 1] + novas + linhas[i + 1:])


def patch_classificador(src: str) -> str:
    if "entre contas correntes" in src:
        raise SystemExit("ABORTADO: sinais ja existem no classificador")
    src = inserir_linhas(src, ANCORA_CLIENTE, SINAIS_CLIENTE.split("\n"),
                         "SINAIS_COMP_CLIENTE")
    src = inserir_linhas(src, ANCORA_ANTIGUIA, SINAIS_ANTIGUIA.split("\n"),
                         "SINAIS_ANTI_GUIA")

    linhas = src.split("\n")
    alvo = None
    for i, l in enumerate(linhas):
        if "Jadlog como PAGADORA" in l:
            if alvo is not None:
                raise SystemExit("ABORTADO: 'Jadlog como PAGADORA' 2+ vezes")
            alvo = i
    if alvo is None:
        raise SystemExit("ABORTADO: nao achei o bloco 'Jadlog como PAGADORA'")

    indent = re.match(r"^(\s*)", linhas[alvo]).group(1)
    bloco = [
        indent + '# --- "Entre contas correntes BB": Creditado e o recebedor ---',
        indent + "# Este layout nao traz o rotulo 'dados do recebedor'.",
        indent + "# Quem recebeu aparece no bloco Creditado; sem isto a",
        indent + "# direcao fica indefinida e o cliente nao e reconhecido.",
        indent + 'i_cred = t.find("creditado")',
        indent + 'if i_cred >= 0 and "jadlog" in t[i_cred:i_cred + 140]:',
        indent + '    return "CLIENTE"',
        "",
    ]
    return "\n".join(linhas[:alvo] + bloco + linhas[alvo:])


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


TESTE = r"""
import sys
print("interpretador:", sys.executable)
try:
    import document_classifier as d
    import pdf_reader as p
except ModuleNotFoundError as e:
    print("DEPENDENCIA_AUSENTE:", e)
    raise SystemExit(3)

import glob
from config import PASTA_ANEXOS_PADRAO, TipoDoc

alvos = glob.glob(str(PASTA_ANEXOS_PADRAO) + "/*/jadlog81826112026 (1).pdf")
if not alvos:
    print("PDF_NAO_ENCONTRADO")
    raise SystemExit(4)
a = alvos[0]

from ocr_engine import extrair_texto
print("direcao   :", d._detectar_direcao(extrair_texto(a)))
t, s = d.classificar(a)
print("classificacao:", t, s)
if t != TipoDoc.COMP_CLIENTE:
    print("FALHOU_TIPO:", t)
    raise SystemExit(5)
r = p.extrair_por_tipo(a, TipoDoc.COMP_CLIENTE)
for k in ("valor_reembolso", "data_reembolso", "nome_pagador",
          "autenticacao", "cnpj_pagador"):
    print("  %-18s %r" % (k, r.get(k)))
print("  formato           ", r.get("formato"))
print("  confianca         ", r.get("confianca"),
      "| completo", r.get("completo"))
"""


def aplicar():
    print("interpretador do patch:", sys.executable)

    # Pre-checagem: se o modulo nem importa aqui, nao adianta gravar nada.
    try:
        import document_classifier as _dc  # noqa: F401
        print("pre-checagem     : OK, document_classifier importa")
    except ModuleNotFoundError as e:
        raise SystemExit(
            "ABORTADO: este interpretador nao importa document_classifier (%s).\n"
            "  Instale a dependencia no .venv ou rode com o python do venv." % e)

    raw_c, raw_r = CLASSIF.read_bytes(), READER.read_bytes()
    crlf_c, crlf_r = b"\r\n" in raw_c, b"\r\n" in raw_r
    novo_c = patch_classificador(raw_c.decode("utf-8-sig").replace("\r\n", "\n"))
    novo_r = patch_reader(raw_r.decode("utf-8-sig").replace("\r\n", "\n"))

    for nome, novo in (("document_classifier.py", novo_c),
                       ("pdf_reader.py", novo_r)):
        try:
            ast.parse(novo)
        except SyntaxError as e:
            raise SystemExit("ABORTADO: sintaxe invalida em %s: %s" % (nome, e))

    CLASSIF.write_bytes(novo_c.replace("\n", "\r\n" if crlf_c else "\n").encode("utf-8"))
    READER.write_bytes(novo_r.replace("\n", "\r\n" if crlf_r else "\n").encode("utf-8"))
    print("gravado\n")
    print("conferindo...")

    res = subprocess.run([sys.executable, "-c", TESTE],
                         capture_output=True, text=True)
    saida = (res.stdout.strip() + "\n" + res.stderr.strip()).strip()
    print(saida)

    if res.returncode == 3:
        print("\nNAO revertido: falta dependencia no interpretador da conferencia.")
        print("O patch esta gravado. Rode a conferencia manualmente com:")
        print('  python -c "import document_classifier"')
        return
    if res.returncode != 0:
        CLASSIF.write_bytes(raw_c)
        READER.write_bytes(raw_r)
        raise SystemExit("\nrevertido: a classificacao nao passou")

    print("\nOK: layout reconhecido como comprovante do cliente")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    src_c = CLASSIF.read_text(encoding="utf-8-sig", errors="ignore")
    print("ancora cliente (25) unica  :",
          len([l for l in src_c.split("\n") if l.rstrip() == ANCORA_CLIENTE]))
    print("ancora anti-guia (30) unica:",
          len([l for l in src_c.split("\n") if l.rstrip() == ANCORA_ANTIGUIA]))
    print("bloco 'Jadlog como PAGADORA':",
          len([l for l in src_c.split("\n") if "Jadlog como PAGADORA" in l]))
    print("sinais ja presentes        :", "entre contas correntes" in src_c)
    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
