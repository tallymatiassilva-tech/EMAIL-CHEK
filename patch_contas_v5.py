"""Corrige a deteccao de direcao do layout "Entre contas correntes BB".

O DEFEITO
    A v4 gravou:
        i_cred = t.find("creditado")
        if i_cred >= 0 and "jadlog" in t[i_cred:i_cred + 140]:
    O documento traz "JAD LOGISTICA LTDA" - com espaco. "jadlog" nao e
    substring de "jad logistica", entao a direcao voltou None e a
    classificacao passou apenas pelo score dos sinais.

A CORRECAO
    Remove os espacos do trecho antes de procurar. Tambem faz o mesmo
    para "debitado", cobrindo o caso inverso (Jadlog pagando).

GUARDA DE REGRESSAO
    Antes de gravar, classifica uma amostra de PDFs. Depois de gravar,
    classifica a mesma amostra. Se algum tipo mudar, restaura e aborta.

USO
    python patch_contas_v5.py            # valida sem gravar
    python patch_contas_v5.py --aplicar
"""
import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path

ALVO = Path("document_classifier.py")
BKP = Path("document_classifier_antes_direcao.py.bak")

ANCORA = '''        i_cred = t.find("creditado")
        if i_cred >= 0 and "jadlog" in t[i_cred:i_cred + 140]:
            return "CLIENTE"'''

NOVO = '''        # "JAD LOGISTICA LTDA" tem espaco entre JAD e LOGISTICA.
        # Sem normalizar, "jadlog" nao casa e a direcao fica indefinida.
        def _sem_espaco(trecho: str) -> str:
            return re.sub(r"\\s+", "", trecho)

        i_cred = t.find("creditado")
        if i_cred >= 0 and "jadlog" in _sem_espaco(t[i_cred:i_cred + 160]):
            return "CLIENTE"
        i_deb = t.find("debitado")
        if i_deb >= 0 and "jadlog" in _sem_espaco(t[i_deb:i_deb + 160]):
            return "JADLOG"'''

AMOSTRA = r"""
import glob, sys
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
            t, s = "ERRO:%s" % e, 0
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


def aplicar():
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_sem_espaco" in src:
        print("ja aplicado: a direcao ja normaliza espacos")
        return
    n = src.count(ANCORA)
    if n != 1:
        raise SystemExit("ABORTADO: ancora da direcao casa %d vez(es)" % n)

    antes = amostra()
    print("amostra antes :", len(antes), "arquivo(s)")

    novo = src.replace(ANCORA, NOVO, 1)
    try:
        ast.parse(novo)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida: %s" % e)

    if not BKP.exists():
        BKP.write_bytes(raw)
    ALVO.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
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

    print("amostra depois:", len(depois), "| nenhum tipo mudou")

    teste = (
        "import glob, document_classifier as d, pdf_reader as p\n"
        "from config import PASTA_ANEXOS_PADRAO, TipoDoc\n"
        "from ocr_engine import extrair_texto\n"
        "a = glob.glob(str(PASTA_ANEXOS_PADRAO) + '/*/jadlog81826112026 (1).pdf')[0]\n"
        "print('direcao:', d._detectar_direcao(extrair_texto(a)))\n"
        "t, s = d.classificar(a)\n"
        "print('classificacao:', t, s)\n"
        "r = p.extrair_por_tipo(a, TipoDoc.COMP_CLIENTE)\n"
        "print('valor', r.get('valor_reembolso'), '| data', r.get('data_reembolso'))\n"
        "print('pagador', r.get('nome_pagador'))\n"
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
    print("ancora da direcao (v4) unica:", src.count(ANCORA))
    print("ja normaliza espacos         :", "_sem_espaco" in src)
    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
