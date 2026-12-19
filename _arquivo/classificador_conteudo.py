"""Classifica documento por CONTEUDO. A funcao classificar() nao recebe nome.

    python classificador_conteudo.py --inspecionar "data/Reembolsos/18106900545290"
    python classificador_conteudo.py --testar "caminho/arquivo.pdf"
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

try:
    import fitz
except ImportError:
    sys.exit("PyMuPDF nao instalado")


# --- 1. LEITORES: a extensao decide COMO LER, nada mais -------------------
def ler_pdf(caminho: Path) -> str:
    partes = []
    with fitz.open(caminho) as doc:
        for pagina in doc:
            partes.append(pagina.get_text("text") or "")
    return "\n".join(partes)


LEITORES = {".pdf": ler_pdf}


def ler_conteudo(caminho: Path) -> str:
    ext = caminho.suffix.lower()
    leitor = LEITORES.get(ext)
    if leitor is None:
        raise NotImplementedError(f"sem leitor para {ext}")
    return leitor(caminho)


# --- 2. NORMALIZACAO -----------------------------------------------------
def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# --- 3. SINAIS DE CONTEUDO ----------------------------------------------
SINAIS = {
    "GUIA_FISCAL": {
        "documento de arrecadacao": 5, "codigo de receita": 5,
        "periodo de apuracao": 4, "guia": 3, "tributo": 3,
        "total a pagar": 3, "vencimento": 2, "principal": 2,
        "retencao": 2, "irrf": 2, "competencia": 2,
        "multa": 1, "juros": 1, "cnpj": 1,
    },
    "COMPROVANTE_JADLOG": {
        "jadlog": 6, "ctrc": 5, "conhecimento de transporte": 5,
        "valor do frete": 4, "frete": 4, "remetente": 3,
        "destinatario": 3, "transportadora": 3, "peso": 2,
        "volume": 2, "rastreamento": 2, "entrega": 1,
    },
    "COMPROVANTE_REEMBOLSO": {
        "reembolso": 5, "ressarcimento": 5, "valor reembolsado": 5,
        "solicitacao de reembolso": 4, "comprovante de pagamento": 3,
        "pagamento realizado": 3, "favorecido": 3,
        "pix": 2, "transferencia": 2, "autenticacao": 2,
    },
}

LIMIAR = 6
MARGEM = 3


@dataclass
class Resultado:
    tipo: str
    confianca: float
    placar: dict
    motivo: str
    sem_texto: bool = False


def classificar(texto: str) -> Resultado:
    norm = normalizar(texto)

    if len(norm) < 80:
        return Resultado("DOCUMENTO_DESCONHECIDO", 0.0, {},
                         "sem camada de texto util", sem_texto=True)

    placar = {}
    for tipo, sinais in SINAIS.items():
        achados = [k for k in sinais if k in norm]
        placar[tipo] = (sum(sinais[k] for k in achados), achados)

    ordenado = sorted(placar.items(), key=lambda kv: kv[1][0], reverse=True)
    (t1, (s1, a1)), (t2, (s2, _)) = ordenado[0], ordenado[1]

    if s1 >= LIMIAR and (s1 - s2) >= MARGEM:
        return Resultado(t1, min(1.0, s1 / 20), placar, "sinais: " + ", ".join(a1))

    s_reemb, a_reemb = placar["COMPROVANTE_REEMBOLSO"]
    if (s_reemb >= 4
            and placar["GUIA_FISCAL"][0] < LIMIAR
            and placar["COMPROVANTE_JADLOG"][0] < LIMIAR):
        return Resultado("COMPROVANTE_REEMBOLSO", min(1.0, s_reemb / 12),
                         placar, "sinais: " + ", ".join(a_reemb))

    return Resultado("DOCUMENTO_DESCONHECIDO", 0.0, placar,
                     f"indefinido: {t1}={s1} x {t2}={s2}")


# --- 4. CLI -------------------------------------------------------------
def inspecionar(alvo: Path) -> None:
    caminhos = sorted(alvo.glob("*")) if alvo.is_dir() else [alvo]
    for caminho in caminhos:
        if not caminho.is_file():
            continue
        print("\n" + "=" * 70)
        print(caminho.name)
        try:
            texto = ler_conteudo(caminho)
        except NotImplementedError as e:
            print(f"  IGNORADO: {e}")
            continue

        norm = normalizar(texto)
        print(f"  {len(texto)} char brutos / {len(norm)} normalizados")

        if len(norm) < 80:
            print("  SEM CAMADA DE TEXTO -> precisa de OCR")
        else:
            print("  --- inicio do texto ---")
            for linha in texto[:600].splitlines():
                if linha.strip():
                    print("  " + linha.strip())

        r = classificar(texto)
        print(f"  => {r.tipo}  (confianca {r.confianca:.2f})")
        print(f"     {r.motivo}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspecionar", metavar="PASTA_OU_ARQUIVO")
    ap.add_argument("--testar", metavar="ARQUIVO")
    args = ap.parse_args()

    alvo = args.inspecionar or args.testar
    if not alvo:
        ap.print_help()
        return

    caminho = Path(alvo)
    if not caminho.exists():
        sys.exit(f"Nao encontrado: {caminho}")
    inspecionar(caminho)


if __name__ == "__main__":
    main()
