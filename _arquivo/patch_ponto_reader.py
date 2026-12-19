"""Le valor com ponto decimal no pdf_reader."""
import argparse, ast
from pathlib import Path

ALVO = Path("pdf_reader.py")
BACKUP = Path("pdf_reader_antes_ponto.py.bak")

HELPERS = '''
_RE_REAL_PONTO = re.compile(r"R\\$\\s*(\\d{1,3}(?:\\.\\d{3})*\\.\\d{2})\\b")


def _ponto_para_float(bruto: str):
    """Converte 307.66 ou 1.234.56 para float. None quando nao da."""
    s = (bruto or "").strip()
    if re.fullmatch(r"\\d+\\.\\d{2}", s):
        return round(float(s), 2)
    ultimo = s.rfind(".")
    if ultimo <= 0:
        return None
    inteiro = re.sub(r"\\D", "", s[:ultimo])
    if not inteiro:
        return None
    try:
        return round(float(inteiro + "." + s[ultimo + 1:]), 2)
    except ValueError:
        return None


def _valor_ponto_unico(texto: str, rotulo_log: dict, campo: str):
    """Valor com ponto decimal quando for o unico do documento."""
    achados = []
    for bruto in _RE_REAL_PONTO.findall(texto or ""):
        valor = _ponto_para_float(bruto)
        if valor is not None and valor not in achados:
            achados.append(valor)
    if len(achados) != 1:
        if len(achados) > 1:
            log.info("%s: %d valores com ponto - ambiguo", campo, len(achados))
        return None
    rotulo_log[campo] = "ponto:valor_unico"
    log.info("%s lido com ponto decimal: %.2f", campo, achados[0])
    return achados[0]


'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pdf_reader.py nao esta nesta pasta.")
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_valor_ponto_unico" in src:
        print("ja aplicado")
        return

    ancora_fn = "def _extrair_comprovante_cliente(texto: str, rotulo_log: dict) -> dict:"
    antigo = (
        '    if campos["valor_reembolso"] is None:\n'
        '        campos["valor_reembolso"] = _maior_valor_seguro(\n'
        '            texto, rotulo_log, "valor_reembolso"\n'
        '        )'
    )
    novo = (
        antigo + '\n\n'
        '    # Comprovante impresso como "R$ 307.66": as regras acima\n'
        '    # procuram virgula e devolvem None. Aceita so quando o valor\n'
        '    # com ponto e unico no documento.\n'
        '    if campos["valor_reembolso"] is None:\n'
        '        campos["valor_reembolso"] = _valor_ponto_unico(\n'
        '            texto, rotulo_log, "valor_reembolso"\n'
        '        )'
    )

    if src.count(ancora_fn) != 1:
        raise SystemExit("ABORTADO: ancora da funcao nao e unica")
    if src.count(antigo) != 1:
        raise SystemExit("ABORTADO: ancora do bloco de valor nao bate (%d)"
                         % src.count(antigo))

    i = src.index(ancora_fn)
    src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]
    src = src.replace(antigo, novo, 1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida: %s" % e)

    print("sintaxe ok. Trocas: helpers + chamada do resgate")

    if not a.aplicar:
        print("nada gravado. Rode com --aplicar.")
        return

    if not BACKUP.exists():
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pdf_reader.py gravado | backup:", BACKUP)


if __name__ == "__main__":
    main()
