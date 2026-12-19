"""Diagnostica por que o comprovante do cliente nao foi reconhecido. v2

Diferencas da v1:
- grava em caminho ABSOLUTO (a v1 usava relativo e o Outlook recusava
  todos os SaveAsFile com 0x80070003, o que zerou a classificacao);
- nao descarta nada por tamanho: registra o tamanho e classifica;
- separa ERRO de salvamento de DESCARTE real;
- deduplica por hash, porque a mesma imagem aparece em varios e-mails;
- agrega por faixa de tamanho e por padrao de nome.

Uso:
    python diagnosticar_anexos_v2.py --amostra 40 --aleatorio
    python diagnosticar_anexos_v2.py --remessa 18131502350239
"""
import argparse
import csv
import hashlib
import random
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter

import database as db
import outlook_reader as ol
from config import PASTA_ANEXOS_PADRAO, Status, TipoDoc
from document_classifier import classificar

EXT_OK = {
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp",
    ".xlsx", ".xls", ".csv",
}
NIVEL_MAX = 8
RE_NUMERO = re.compile(r"(?<![0-9])(\d{14})(?![0-9])")
SEM_COMPROVANTE = (Status.AGUARDANDO, Status.INCOMPLETA)

PASTA_TEMP = Path("_diagnostico_temp").resolve()
ARQ_CSV = Path("_diagnostico_anexos.csv")

FAIXAS = (
    (0, 5000, "<5KB"),
    (5000, 15000, "5-15KB"),
    (15000, 50000, "15-50KB"),
    (50000, 200000, "50-200KB"),
    (200000, None, ">200KB"),
)

LINHAS = []
POR_FAIXA = {}
POR_PADRAO = Counter()
ERROS = []


def faixa(tam):
    for ini, fim, rotulo in FAIXAS:
        if fim is None or tam < fim:
            if tam >= ini:
                return rotulo
    return "?"


def padrao_nome(nome):
    """Troca digitos por #, para agrupar image001.png, image002.png..."""
    return re.sub(r"\d+", "#", Path(nome).name.lower())


def remessas_pendentes():
    raiz = Path(PASTA_ANEXOS_PADRAO)
    if not raiz.is_dir():
        return []
    alvos = []
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        if reg.get("caminho_comp_cliente"):
            continue
        if reg.get("status") not in SEM_COMPROVANTE:
            continue
        alvos.append(pasta.name)
    return alvos


def indexar(ns, alvos, dias=730):
    indice = {}

    def andar(pasta, prefixo, nivel=0):
        if nivel > NIVEL_MAX:
            return
        caminho = prefixo + "/" + pasta.Name if prefixo else pasta.Name

        try:
            itens = pasta.Items
        except Exception:
            itens = None

        if itens is not None and dias:
            corte = (datetime.now() - timedelta(days=dias)).strftime(
                "%d/%m/%Y %H:%M %p"
            )
            try:
                itens = itens.Restrict("[ReceivedTime] >= '" + corte + "'")
            except Exception:
                pass

        if itens is not None:
            try:
                for item in itens:
                    try:
                        if getattr(item, "Class", None) != ol.CLASSE_EMAIL:
                            continue
                        assunto = item.Subject or ""
                    except Exception:
                        continue
                    for m in RE_NUMERO.finditer(assunto):
                        n = m.group(1)
                        if n in alvos:
                            indice.setdefault(n, []).append(
                                (caminho, assunto, item)
                            )
            except Exception:
                pass

        try:
            filhas = list(pasta.Folders)
        except Exception:
            filhas = []
        for sub in filhas:
            try:
                andar(sub, caminho, nivel + 1)
            except Exception:
                continue

    for loja in ns.Folders:
        try:
            andar(loja, "")
        except Exception:
            pass
    return indice


def analisar(numero, itens, cache):
    pasta_remessa = (PASTA_TEMP / numero).resolve()
    if pasta_remessa.exists():
        shutil.rmtree(pasta_remessa)
    pasta_remessa.mkdir(parents=True, exist_ok=True)

    print()
    print("=== %s | %d e-mail(s) ===" % (numero, len(itens)))

    for pasta, assunto, item in itens:
        try:
            anexos = item.Attachments
            total = int(anexos.Count)
        except Exception:
            continue

        for i in range(1, total + 1):
            try:
                a = anexos.Item(i)
                nome = str(a.FileName or "") or "anexo_%02d" % i
                try:
                    tam = int(a.Size)
                except Exception:
                    tam = 0
            except Exception as e:
                ERROS.append([numero, "?", 0, "ERRO_LEITURA", str(e)[:90]])
                continue

            ext = Path(nome).suffix.lower()
            f = faixa(tam)
            POR_PADRAO[padrao_nome(nome)] += 1

            if ext not in EXT_OK:
                print("    - %-40s %8d B  %-9s EXTENSAO %s"
                      % (nome[:40], tam, f, ext or "(sem)"))
                LINHAS.append([numero, nome, tam, f, "DESCARTE_EXT", 0, ext])
                continue

            alvo = (pasta_remessa / ("%02d_%s" % (i, nome))).resolve()
            if alvo.exists():
                alvo = (pasta_remessa / ("%02d_%s" % (i, nome.replace(".", "_.")))).resolve()

            try:
                a.SaveAsFile(str(alvo))
            except Exception as e:
                print("    - %-40s %8d B  %-9s ERRO AO SALVAR: %s"
                      % (nome[:40], tam, f, str(e)[:45]))
                ERROS.append([numero, nome, tam, "ERRO_SALVAR", str(e)[:90]])
                LINHAS.append([numero, nome, tam, f, "ERRO_SALVAR", 0, ext])
                continue

            try:
                h = hashlib.sha256(alvo.read_bytes()).hexdigest()
            except OSError:
                h = nome

            if h in cache:
                tipo, conf = cache[h]
                marca = " (repetido)"
            else:
                try:
                    tipo, conf = classificar(alvo)
                except Exception as e:
                    tipo, conf = "ERRO_CLASSIFICAR", 0.0
                    ERROS.append([numero, nome, tam, "ERRO_CLASSIFICAR", str(e)[:90]])
                cache[h] = (tipo, conf)
                marca = ""

            POR_FAIXA.setdefault(f, Counter())[tipo] += 1
            destaque = " <== CLIENTE" if tipo == TipoDoc.COMP_CLIENTE else ""
            print("    - %-40s %8d B  %-9s %s (%.0f%%)%s%s"
                  % (nome[:40], tam, f, tipo, conf, marca, destaque))

            LINHAS.append([numero, nome, tam, f, tipo, round(float(conf), 1), ext])

    shutil.rmtree(pasta_remessa, ignore_errors=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--amostra", type=int, default=40)
    p.add_argument("--aleatorio", action="store_true")
    p.add_argument("--remessa")
    args = p.parse_args()

    if args.remessa:
        alvos = [args.remessa.strip()]
    else:
        pendentes = remessas_pendentes()
        print("remessas pendentes:", len(pendentes))
        if not pendentes:
            return
        if args.aleatorio:
            random.shuffle(pendentes)
        alvos = pendentes[: args.amostra]

    print("amostra:", len(alvos))
    print("indexando o Outlook...")
    ns = ol._conectar()
    indice = indexar(ns, set(alvos))

    PASTA_TEMP.mkdir(parents=True, exist_ok=True)
    cache = {}
    for numero in alvos:
        itens = indice.get(numero)
        if not itens:
            print()
            print("=== %s | sem e-mail ===" % numero)
            LINHAS.append([numero, "", 0, "-", "SEM_EMAIL", 0, ""])
            continue
        analisar(numero, itens, cache)
    shutil.rmtree(PASTA_TEMP, ignore_errors=True)

    with ARQ_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["remessa", "arquivo", "bytes", "faixa", "tipo", "confianca", "ext"])
        w.writerows(LINHAS)

    print()
    print("=" * 62)
    print("POR FAIXA DE TAMANHO")
    print("=" * 62)
    for _, _, rotulo in FAIXAS:
        tipos = POR_FAIXA.get(rotulo)
        if not tipos:
            continue
        total = sum(tipos.values())
        print()
        print("  %s  (%d anexo(s))" % (rotulo, total))
        for t in sorted(tipos, key=tipos.get, reverse=True):
            print("      %-30s %d" % (t, tipos[t]))

    print()
    print("=" * 62)
    print("PADROES DE NOME MAIS COMUNS")
    print("=" * 62)
    for nome, n in POR_PADRAO.most_common(15):
        print("  %-44s %d" % (nome[:44], n))

    if ERROS:
        print()
        print("=" * 62)
        print("ERROS")
        print("=" * 62)
        for e in ERROS[:20]:
            print("  %s | %-30s | %s | %s" % tuple(str(x)[:30] for x in e))
        print("  total:", len(ERROS))

    print()
    print("planilha:", ARQ_CSV.name)


if __name__ == "__main__":
    main()
