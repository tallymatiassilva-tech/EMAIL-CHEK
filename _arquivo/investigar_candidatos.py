"""Investiga os candidatos a comprovante do cliente de uma remessa.

Uso:
    python investigar_candidatos.py 18131502350239

Varre TODAS as pastas do Outlook atras de e-mails que citem o numero,
salva cada anexo em _candidatos/<remessa> e classifica o que salvou.

Ignora assinatura de e-mail (~WRD*.jpg e image00* pequenas): sao logo,
nao documento. Deduplica por hash, porque a mesma imagem aparece em
varios e-mails da thread.

Somente leitura no Outlook. Nao grava no banco.
"""
import hashlib
import sys
from pathlib import Path

import outlook_reader as ol
from document_classifier import classificar

EXT_OK = {
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp",
    ".xlsx", ".xls", ".csv",
}
MIN_BYTES = 15000
MAX_ANEXOS = 40
NIVEL_MAX = 8
ASSINATURA = ("~wrd", "image00")


def _varrer(pasta, numero, prefixo, achados, nivel=0):
    if nivel > NIVEL_MAX:
        return
    caminho = prefixo + "/" + pasta.Name if prefixo else pasta.Name

    try:
        itens = list(pasta.Items)
    except Exception:
        itens = []

    for item in itens:
        try:
            if getattr(item, "Class", None) != ol.CLASSE_EMAIL:
                continue
            assunto = item.Subject or ""
            try:
                corpo = item.Body or ""
            except Exception:
                corpo = ""
            if numero not in assunto and numero not in corpo:
                continue
            achados.append((caminho, assunto, item))
        except Exception:
            continue

    try:
        filhas = list(pasta.Folders)
    except Exception:
        filhas = []
    for sub in filhas:
        try:
            _varrer(sub, numero, caminho, achados, nivel + 1)
        except Exception:
            continue


def main():
    if len(sys.argv) < 2:
        raise SystemExit("uso: python investigar_candidatos.py <numero>")
    numero = sys.argv[1].strip()

    destino = Path("_candidatos", numero).resolve()
    destino.mkdir(parents=True, exist_ok=True)

    print("varrendo o Outlook atras de", numero, "...")
    ns = ol._conectar()
    achados = []
    for loja in ns.Folders:
        try:
            _varrer(loja, numero, "", achados)
        except Exception as e:
            print("aviso:", getattr(loja, "Name", "?"), "-", e)

    print("e-mails com o numero:", len(achados))
    print()

    vistos = {}
    candidatos = []
    total_anexos = 0

    for pasta, assunto, item in achados:
        try:
            anexos = item.Attachments
            n = int(anexos.Count)
        except Exception:
            continue

        for j in range(1, n + 1):
            if total_anexos >= MAX_ANEXOS:
                break
            try:
                a = anexos.Item(j)
                nome = str(a.FileName or "") or "anexo_%02d" % j
                try:
                    tam = int(a.Size)
                except Exception:
                    tam = 0
            except Exception as e:
                print("  anexo ilegivel em", assunto[:50], "-", e)
                continue

            ext = Path(nome).suffix.lower()
            if ext not in EXT_OK:
                continue
            if tam and tam < MIN_BYTES:
                continue
            if nome.lower().startswith(ASSINATURA) and tam < MIN_BYTES:
                continue

            alvo = destino / ("%02d_%s" % (len(candidatos) + 1, nome))
            if alvo.exists():
                alvo = destino / ("%02d_%s" % (len(candidatos) + 1, nome.replace(".", "_.")))
            try:
                a.SaveAsFile(str(alvo))
            except Exception as e:
                print("  falhou ao salvar", nome, "-", e)
                continue

            total_anexos += 1
            h = hashlib.sha256(alvo.read_bytes()).hexdigest()
            if h in vistos:
                print("  duplicado (igual a %s): %s" % (vistos[h], nome))
                alvo.unlink(missing_ok=True)
                continue
            vistos[h] = nome

            candidatos.append(
                {"arquivo": alvo, "origem": pasta, "assunto": assunto, "bytes": alvo.stat().st_size}
            )

    print("candidatos unicos:", len(candidatos))
    print()
    print("%-34s %9s  %-24s %s" % ("ARQUIVO", "BYTES", "TIPO", "ORIGEM"))
    print("-" * 100)

    for c in candidatos:
        try:
            tipo, conf = classificar(c["arquivo"])
        except Exception as e:
            tipo, conf = "erro", 0.0
        print(
            "%-34s %9d  %-24s %s"
            % (c["arquivo"].name[:34], c["bytes"], "%s (%.0f%%)" % (tipo, conf), c["origem"][-40:])
        )

    print()
    print("arquivos em:", destino)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("interrompido")
