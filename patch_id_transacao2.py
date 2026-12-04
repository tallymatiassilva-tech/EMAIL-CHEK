"""ID da transacao no PIX, com ancoragem por funcao.

POR QUE ESTE SCRIPT EXISTE
    A ancora do bloco nome/autenticacao aparece 2x no pdf_reader.py, mas a
    funcao _extrair_comprovante_cliente aparece 1x. Trocar as cegas poderia
    alterar uma copia legada. Este script localiza o corpo da funcao alvo e
    so age dentro dele.

DIAGNOSTICO
    Lista cada ocorrencia com numero de linha e a funcao que a envolve.
    Se a segunda estiver numa funcao morta, nada muda. Se estiver num
    caminho vivo, a saida mostra o nome e voce me diz.

O QUE O PATCH FAZ
    Insere _buscar_id_transacao antes da funcao e acrescenta a chamada no
    fim do corpo de _extrair_comprovante_cliente. Le "ID da transacao:" e
    aceita o UUID na mesma linha ou ate duas depois.

USO
    python patch_id_transacao2.py            # so diagnostica
    python patch_id_transacao2.py --aplicar  # diagnostica e grava
"""
import argparse
import ast
from pathlib import Path

ALVO = Path("pdf_reader.py")
BACKUP = Path("pdf_reader_antes_idtransacao.py.bak")

ANCORA_FN = "def _extrair_comprovante_cliente(texto: str, rotulo_log: dict) -> dict:"
LINHA_NOME = '    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)'
LINHA_AUT = '    campos["autenticacao"] = _buscar_autenticacao(texto, rotulo_log)'

NOVAS_LINHAS = [
    '    # PIX nao tem autenticacao: o identificador dele e o ID da transacao.',
    '    campos["id_transacao"] = _buscar_id_transacao(texto, rotulo_log)',
]

HELPERS = r'''
# ---------------------------------------------------------------------------
# ID DA TRANSAÇÃO (PIX)
#
# O comprovante do PIX não tem campo de autenticação — a palavra não existe
# no documento. O identificador único dele é o "ID da transação", impresso
# com o rótulo e o valor em linhas separadas:
#
#     ID da transação:
#     74ad4f86-ecbd-4483-9ac1-18b9cc966bcc
#
# Aceita o UUID na mesma linha do rótulo ou até duas linhas depois. Sem UUID
# válido devolve None e o campo fica NAO_LIDO, como já era.
# ---------------------------------------------------------------------------

_RE_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)


def _buscar_id_transacao(texto: str, rotulo_log: dict) -> str | None:
    """Procura o ID da transação do comprovante PIX."""
    linhas = (texto or "").splitlines()
    for i, linha in enumerate(linhas):
        if not re.search(r"id\s*(?:da)?\s*transa", linha, re.IGNORECASE):
            continue
        for j in range(i, min(len(linhas), i + 3)):
            achado = _RE_UUID.search(linhas[j])
            if achado:
                rotulo_log["id_transacao"] = "rotulo:id_transacao"
                return achado.group(0).lower()
    return None


'''


def envolvente(linhas, alvo):
    """Nome da ultima funcao definida antes da linha alvo."""
    for i in range(alvo, -1, -1):
        if linhas[i].startswith("def "):
            return i, linhas[i][:70]
    return None, "(topo do arquivo)"


def diagnosticar(src):
    linhas = src.split("\n")
    ocorrencias = []

    for i in range(len(linhas) - 1):
        if linhas[i].rstrip() == LINHA_NOME and linhas[i + 1].rstrip() == LINHA_AUT:
            ocorrencias.append(i)

    print("=" * 78)
    print("DIAGNOSTICO DAS OCORRENCIAS")
    print("=" * 78)
    print("  linhas:", len(linhas))
    print("  def _extrair_comprovante_cliente:",
          sum(1 for l in linhas if l.startswith(ANCORA_FN)), "ocorrencia(s)")
    print("  bloco nome/autenticacao:", len(ocorrencias), "ocorrencia(s)")
    print()

    for i in ocorrencias:
        inicio, nome = envolvente(linhas, i)
        print("  L%-5d dentro de: %s" % (i + 1, nome))
        for j in range(max(0, i - 4), min(len(linhas), i + 6)):
            marca = ">>" if j in (i, i + 1) else "  "
            if linhas[j].strip():
                print("      %s %4d | %s" % (marca, j + 1, linhas[j][:78]))
        print()

    return ocorrencias


def aplicar(src, ocorrencias):
    linhas = src.split("\n")

    idx_fn = [i for i, l in enumerate(linhas) if l.startswith(ANCORA_FN)]
    if len(idx_fn) != 1:
        raise SystemExit("ABORTADO: funcao alvo aparece %d vez(es)" % len(idx_fn))
    ini = idx_fn[0]

    # Fim do corpo: proxima linha que comeca na coluna 0 com def/class
    fim = len(linhas)
    for i in range(ini + 1, len(linhas)):
        if linhas[i].startswith(("def ", "class ")) or (
            linhas[i] and not linhas[i][0].isspace() and linhas[i].strip()
        ):
            fim = i
            break

    dentro = [i for i in ocorrencias if ini <= i < fim]
    fora = [i for i in ocorrencias if not (ini <= i < fim)]

    print("  ocorrencias dentro da funcao alvo:", len(dentro))
    print("  ocorrencias fora (ignoradas)      :", len(fora),
          [i + 1 for i in fora])

    if len(dentro) != 1:
        raise SystemExit(
            "ABORTADO: esperava 1 ocorrencia dentro da funcao, achei %d. "
            "Nada gravado." % len(dentro)
        )

    alvo = dentro[0]
    linhas[alvo + 2:alvo + 2] = NOVAS_LINHAS
    linhas[ini:ini] = HELPERS.lstrip("\n").rstrip("\n").split("\n") + [""]

    novo = "\n".join(linhas)
    try:
        ast.parse(novo)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)
    return novo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pdf_reader.py nao esta nesta pasta.")

    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_buscar_id_transacao" in src:
        print("ja aplicado: pdf_reader.py tem _buscar_id_transacao")
        return
    if "import re" not in src:
        raise SystemExit("ABORTADO: import re ausente")

    ocorrencias = diagnosticar(src)

    if not a.aplicar:
        print("nada gravado. Rode com --aplicar.")
        return

    print("=" * 78)
    print("APLICANDO")
    print("=" * 78)
    novo = aplicar(src, ocorrencias)

    if BACKUP.exists():
        print("  backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("  pdf_reader.py gravado")
    print("  backup:", BACKUP)


if __name__ == "__main__":
    main()
