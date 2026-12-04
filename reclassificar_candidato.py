"""Reclassifica um candidato salvo em _candidatos/<remessa>.

Uso:
    python reclassificar_candidato.py 18131502350239 01_image003.jpg
"""
import sys
from pathlib import Path

from document_classifier import classificar
from config import TipoDoc


def main():
    if len(sys.argv) < 3:
        raise SystemExit("uso: python reclassificar_candidato.py <remessa> <arquivo>")
    alvo = Path("_candidatos") / sys.argv[1] / sys.argv[2]
    if not alvo.is_file():
        raise SystemExit("nao achei: " + str(alvo))

    tipo, conf = classificar(alvo)
    print()
    print(alvo.name)
    print("  tipo      :", tipo)
    print("  confianca :", conf)
    if tipo == TipoDoc.COMP_CLIENTE:
        print("  ==> reconhecido como COMPROVANTE DO CLIENTE")
    else:
        print("  ==> ainda nao reconhecido")
        print("     rode: python ver_texto_candidato.py", sys.argv[2])
        print("     e me mande as linhas do texto que identificam o pagamento")


if __name__ == "__main__":
    main()
