"""Mostra o texto que o OCR leu de um arquivo salvo em _candidatos.

Uso:
    python ver_texto_candidato.py 01_image003.jpg

Sem argumento, lista os arquivos disponiveis.
"""
import sys
from pathlib import Path

from ocr_engine import extrair_texto

REMESSA = "18131502350239"


def main():
    pasta = Path("_candidatos", REMESSA)
    if not pasta.is_dir():
        raise SystemExit("pasta nao encontrada: " + str(pasta))

    if len(sys.argv) < 2:
        print("arquivos disponiveis:")
        for f in sorted(pasta.iterdir()):
            print("  ", f.name)
        print()
        print("uso: python ver_texto_candidato.py <arquivo>")
        return

    alvo = pasta / sys.argv[1]
    if not alvo.is_file():
        raise SystemExit("nao achei: " + alvo.name)

    texto = extrair_texto(alvo) or ""
    print("=" * 70)
    print(alvo.name, "|", len(texto), "caracteres")
    print("=" * 70)
    print(texto)
    print("=" * 70)


if __name__ == "__main__":
    main()
