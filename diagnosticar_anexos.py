"""Diagnostica por que o comprovante do cliente nao foi reconhecido.

Uso:
    python diagnosticar_anexos.py --amostra 40
    python diagnosticar_anexos.py --amostra 40 --aleatorio
    python diagnosticar_anexos.py --remessa 18131502350239

Para cada remessa da amostra, mostra TODOS os anexos encontrados nos
e-mails que citam o numero, inclusive os descartados, com o motivo do
descarte. Classifica os que passaram pelo filtro.

Gera _diagnostico_anexos.csv com uma linha por anexo e imprime um
resumo agregado no final.

Somente leitura. Nao copia nada para a pasta das remessas.
"""
import argparse
import csv
import random
import re
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import database as db
import outlook_reader as ol
from config import PASTA_ANEXOS_PADRAO, Status, TipoDoc
from document_classifier import classificar

EXT_OK = {
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp",
    ".xlsx", ".xls", ".csv",
}
MIN_BYTES = 15000
NIVEL_MAX = 8
RE_NUMERO = re.compile(r"(?<![0-9])(\d{14})(?![0-9])")
SEM_COMPROVANTE = (Status.AGUARDANDO, Status.INCOMPLETA)

PASTA_TEMP = Path("_diagnostico_temp")
ARQ_CSV = Path("_diagnostico_anexos.csv")

LINHAS = []
RESUMO = {"remessas": 0, "anexos": 0, "descartados": 0, "classificados": 0}
POR_TIPO = {}
POR_MOTIVO = {}


def remessas_pendentes():
    raiz = Path(PASTA_ANEXOS_PADRAO)
    if not raiz.is_dir():
        return []
    alvos = []
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        registro = db.buscar_por_remessa(pasta.name)
        if not registro:
            continue
        if registro.get("caminho_comp_cliente"):
            continue
        if registro.get("status") not in SEM_COMPROVANTE:
            continue
        alvos.append(pasta.name)
    return alvos


def indexar(ns, alvos, dias=730):
    """Uma passada pelo Outlook. numero -> lista de (pasta, assunto, item)."""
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
                            indice.setdefault(n, []).append((caminho, assunto, item))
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


def _motivo_descarte(nome, tam):
    """Por que o anexo nao entrou na classificacao."""
    ext = Path(nome).suffix.lower()
    if ext not in EXT_OK:
        return "extensao: " + (ext or "sem extensao")
    if tam and tam < MIN_BYTES:
        return "tamanho: %d bytes" % tam
    if nome.lower().startswith("~wrd"):
        return "assinatura ~WRD"
    return None


def analisar_remessa(numero, itens, temp_raiz):
    temp = temp_raiz / numero
    if temp.exists():
        shutil.rmtree(temp)
    temp.mkdir(parents=True, exist_ok=True)

    RESUMO["remessas"] += 1
    print()
    print("=== %s | %d e-mail(s) ===" % (numero, len(itens)))

    for pasta, assunto, item in itens:
        try:
            anexos = item.Attachments
            total = int(anexos.Count)
        except Exception:
            continue

        print("  de: %s | %s" % (pasta[-38:], assunto[:45]))
        for i in range(1, total + 1):
            try:
                a = anexos.Item(i)
                nome = str(a.FileName or "") or "anexo_%02d" % i
                try:
                    tam = int(a.Size)
                except Exception:
                    tam = 0
            except Exception:
                continue

            RESUMO["anexos"] += 1
            motivo = _motivo_descarte(nome, tam)
            tipo, conf, linha = "DESCARTADO", 0.0, None

            if motivo:
                RESUMO["descartados"] += 1
                chave = motivo.split(":")[0]
                POR_MOTIVO[chave] = POR_MOTIVO.get(chave, 0) + 1
                print("    - %-42s %7d B  descartado (%s)" % (nome[:42], tam, motivo))
            else:
                alvo = temp / ("%02d_%s" % (i, nome))
                try:
                    a.SaveAsFile(str(alvo))
                    tipo, conf = classificar(alvo)
                    RESUMO["classificados"] += 1
                    POR_TIPO[tipo] = POR_TIPO.get(tipo, 0) + 1
                    marca = " <== CLIENTE" if tipo == TipoDoc.COMP_CLIENTE else ""
                    print("    - %-42s %7d B  %s (%.0f%%)%s"
                          % (nome[:42], tam, tipo, conf, marca))
                except Exception as e:
                    tipo = "ERRO"
                    print("    - %-42s %7d B  erro: %s" % (nome[:42], tam, e))

            LINHAS.append(
                [numero, nome, tam, tipo, round(float(conf), 1), motivo or "", assunto]
            )

    shutil.rmtree(temp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description="Diagnostica o reconhecimento de comprovantes.")
    p.add_argument("--amostra", type=int, default=40)
    p.add_argument("--aleatorio", action="store_true")
    p.add_argument("--remessa", help="analisa apenas esta remessa")
    args = p.parse_args()

    if args.remessa:
        alvos = [args.remessa.strip()]
    else:
        pendentes = remessas_pendentes()
        print("remessas pendentes:", len(pendentes))
        if not pendentes:
            print("nada a diagnosticar")
            return
        if args.aleatorio:
            random.shuffle(pendentes)
        alvos = pendentes[: args.amostra]

    print("amostra:", len(alvos))
    print("indexando o Outlook...")
    ns = ol._conectar()
    indice = indexar(ns, set(alvos))
    print("remessas com e-mail:", len(indice))

    PASTA_TEMP.mkdir(exist_ok=True)
    for numero in alvos:
        itens = indice.get(numero)
        if not itens:
            print()
            print("=== %s | sem e-mail ===" % numero)
            LINHAS.append([numero, "", 0, "SEM_EMAIL", 0.0, "", ""])
            continue
        analisar_remessa(numero, itens, PASTA_TEMP)
    shutil.rmtree(PASTA_TEMP, ignore_errors=True)

    with ARQ_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["remessa", "arquivo", "bytes", "tipo", "confianca", "motivo", "assunto"])
        w.writerows(LINHAS)

    print()
    print("=" * 60)
    print("RESUMO")
    print("=" * 60)
    for k, v in RESUMO.items():
        print("  %-16s %d" % (k + ":", v))
    print()
    print("  por tipo de documento:")
    for k in sorted(POR_TIPO, key=POR_TIPO.get, reverse=True):
        print("    %-34s %d" % (k, POR_TIPO[k]))
    if POR_MOTIVO:
        print()
        print("  descartados por motivo:")
        for k in sorted(POR_MOTIVO, key=POR_MOTIVO.get, reverse=True):
            print("    %-34s %d" % (k, POR_MOTIVO[k]))
    print()
    print("  planilha:", ARQ_CSV.name)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("interrompido")
