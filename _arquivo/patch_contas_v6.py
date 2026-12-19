"""Corrige a deteccao de direcao - ancora por regex, nao por indentacao.

POR QUE A v5 ABORTOU
    A ancora da v5 tinha 8 espacos de indentacao:
        ANCORA = '        i_cred = t.find("creditado")'
    Mas a v4 inseriu o bloco com 4 espacos, herdados da linha
    "# --- Jadlog como PAGADORA ---". Zero ocorrencias, abortou.

    Esta versao localiza a linha pelo conteudo e herda a indentacao
    dela, entao nao depende de acertar espacos.

O DEFEITO A CORRIGIR
    O documento diz "JAD LOGISTICA LTDA" - com espaco. A v4 compara
    "jadlog" contra o trecho cru, e "jadlog" nao e substring de
    "jad logistica". A direcao voltou None.

GUARDA
    Classifica ~24 PDFs antes e depois. Se algum tipo mudar, restaura.

USO
    python patch_contas_v6.py            # valida sem gravar
    python patch_contas_v6.py --aplicar
"""
import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path

ALVO = Path("document_classifier.py")
BKP = Path("document_classifier_antes_direcao2.py.bak")

NOVO_BLOCO = [
    'def _sem_espaco(trecho: str) -> str:',
    '    return re.sub(r"\\s+", "", trecho)',
    '',
    '# "JAD LOGISTICA LTDA" tem espaco. Sem normalizar, "jadlog" nao',
    '# casa e a direcao fica indefinida.',
    'i_cred = t.find("creditado")',
    'if i_cred >= 0 and "jadlog" in _sem_espaco(t[i_cred:i_cred + 160]):',
    '    return "CLIENTE"',
    'i_deb = t.find("debitado")',
    'if i_deb >= 0 and "jadlog" in _sem_espaco(t[i_deb:i_deb + 160]):',
    '    return "JADLOG"',
]

AMOSTRA = r"""
import sys
import document_classifier as d
from config import PASTA_ANEXOS_PADRAO

linhas = []
pastas = sorted(p for p in PASTA_ANEXOS_PADRAO.iterdir() if p.is_dir())[:12]
for pasta in pastas:
    pdfs = sorted(f for f in pasta.iterdir()
                  if f.is_file() and f.suffix.lower() == ".pdf")[:2]
    for f in pdfs:
        try:
            t, s = d.classificar(f)
        except Exception as e:
            t = "ERRO:%s" % e
        linhas.append("%s|%s" % (f.name, t))
print("\n".join(linhas))
"""


def amostra():
    res = subprocess.run([sys.executable, "-c", AMOSTRA],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit("ABORTADO: amostra falhou:\n" + res.stderr[-600:])
    linhas = [l for l in res.stdout.strip().split("\n") if l.strip()]
    return dict(l.split("|", 1) for l in linhas if "|" in l)


def localizar(linhas):
    """Acha o bloco da v4 pelo conteudo, sem depender de indentacao."""
    for i, l in enumerate(linhas):
        if 'i_cred = t.find("creditado")' not in l:
            continue
        if i + 2 >= len(linhas):
            continue
        if "if i_cred >= 0" not in linhas[i + 1]:
            raise SystemExit("ABORTADO: a linha seguinte nao e o if esperado")
        if 'return "CLIENTE"' not in linhas[i + 2]:
            raise SystemExit("ABORTADO: a terceira linha nao e o return")
        return i
    raise SystemExit(
        "ABORTADO: nao achei 'i_cred = t.find(\"creditado\")' no arquivo.\n"
        "  Se a v4 nao foi aplicada, rode-a primeiro."
    )


def aplicar():
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_sem_espaco" in src:
        print("ja aplicado: a direcao ja normaliza espacos")
        return

    linhas = src.split("\n")
    idx = localizar(linhas)
    indent = re.match(r"^(\s*)", linhas[idx]).group(1)
    print("bloco encontrado na linha %d | indentacao: %d espaco(s)"
          % (idx + 1, len(indent)))

    novo = [indent + l if l else "" for l in NOVO_BLOCO]
    linhas = linhas[:idx] + novo + linhas[idx + 3:]
    texto = "\n".join(linhas)

    try:
        ast.parse(texto)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida: %s" % e)

    antes = amostra()
    print("amostra antes : %d arquivo(s)" % len(antes))

    if not BKP.exists():
        BKP.write_bytes(raw)
    ALVO.write_bytes(texto.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("gravado | backup:", BKP.name)

    depois = amostra()
    mudou = {k: (antes.get(k), depois.get(k))
             for k in set(antes) | set(depois) if antes.get(k) != depois.get(k)}
    if mudou:
        ALVO.write_bytes(raw)
        print("REVERTIDO: a classificacao mudou em %d arquivo(s)" % len(mudou))
        for k, (a, b) in list(mudou.items())[:8]:
            print("   %-38s %s -> %s" % (k[:38], a, b))
        return
    print("amostra depois: %d arquivo(s) | nenhum tipo mudou" % len(depois))

    teste = (
        "import glob, document_classifier as d, pdf_reader as p\n"
        "from config import PASTA_ANEXOS_PADRAO, TipoDoc\n"
        "from ocr_engine import extrair_texto\n"
        "a = glob.glob(str(PASTA_ANEXOS_PADRAO) + '/*/jadlog81826112026 (1).pdf')[0]\n"
        "print('direcao     :', d._detectar_direcao(extrair_texto(a)))\n"
        "t, s = d.classificar(a)\n"
        "print('classificacao:', t, s)\n"
        "r = p.extrair_por_tipo(a, TipoDoc.COMP_CLIENTE)\n"
        "print('valor        :', r.get('valor_reembolso'))\n"
        "print('data         :', r.get('data_reembolso'))\n"
        "print('pagador      :', r.get('nome_pagador'))\n"
    )
    print()
    res = subprocess.run([sys.executable, "-c", teste],
                         capture_output=True, text=True)
    print(res.stdout.strip() or res.stderr.strip()[-500:])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
    linhas = src.split("\n")
    tem_v4 = any('i_cred = t.find("creditado")' in l for l in linhas)
    print("bloco da v4 presente :", tem_v4)
    print("ja normaliza espacos :", "_sem_espaco" in src)
    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
