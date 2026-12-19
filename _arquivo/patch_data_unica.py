"""Resgata a data do reembolso quando o texto traz exatamente uma data.

O PROBLEMA
    Nesses comprovantes a data nao vem com rotulo. Ela aparece solta:
    "02/12/2026" numa linha e "02/12/2026, 12:16" em outra. O extrator
    busca por rotulo ("Data do reembolso", "Pago em") e nao acha, mesmo
    com a data legivel no texto.

A REGRA
    Uma unica data no documento nao e ambigua. Se o comprovante do cliente
    nao tem data por rotulo e o texto traz uma so data valida, essa e a
    data do reembolso. Com duas ou mais, nada muda: continua NAO_LIDO,
    porque aí sim existe duvida real sobre qual usar.

    E a mesma regra que voce aplicou ao CNPJ e ao valor: so apontar
    pendencia quando o dado esta ilegivel ou ambiguo.

PATCH
    pipeline.py ganha _resgatar_data_unica(), chamada em _extrair_documento
    logo apos a extracao. Nao mexe no pdf_reader.

USO
    python patch_data_unica.py             # so mede, nao grava
    python patch_data_unica.py --aplicar   # mede e aplica
"""
import argparse
import ast
import re
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

ALVO = Path("pipeline.py")
BACKUP = Path("pipeline_antes_data_unica.py.bak")

RE_DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")

HELPERS = '''
# ---------------------------------------------------------------------------
# DATA DO REEMBOLSO: RESGATE POR DATA UNICA
#
# Comprovantes de nome numerico (3705961.pdf, 3699059.pdf) trazem a data
# solta no texto, sem rotulo. O extrator busca por rotulo e devolve NAO_LIDO
# mesmo com a data legivel.
#
# Uma unica data no documento nao e ambigua. Com duas ou mais, continua
# NAO_LIDO, porque existe duvida real sobre qual usar.
#
# Mesma regra ja aplicada ao CNPJ da guia e ao valor por fallback: apontar
# pendencia somente quando o dado esta ilegivel ou ambiguo.
# ---------------------------------------------------------------------------

_RE_DATA_UNICA = re.compile(r"\\b(\\d{1,2})[/.-](\\d{1,2})[/.-](\\d{2,4})\\b")


def _datas_do_texto(texto: str) -> list:
    """Lista as datas validas e distintas do texto, em ordem de aparição."""
    vistas = []
    for dia, mes, ano in _RE_DATA_UNICA.findall(texto or ""):
        d, m, a = int(dia), int(mes), int(ano)
        if a < 100:
            a += 2000
        if not (1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100):
            continue
        normal = "%02d/%02d/%d" % (d, m, a)
        if normal not in vistas:
            vistas.append(normal)
    return vistas


def _resgatar_data_unica(tipo, dados: dict) -> dict:
    """Preenche data_reembolso quando o texto traz uma unica data valida."""
    if tipo != TipoDoc.COMP_CLIENTE:
        return dados
    if not isinstance(dados, dict):
        return dados
    if dados.get("data_reembolso"):
        return dados
    estados = dados.get("estados")
    if not isinstance(estados, dict):
        estados = {}
    if estados.get("data_reembolso") == CAMPO_OK:
        return dados

    datas = _datas_do_texto(dados.get("texto") or "")
    if len(datas) != 1:
        if len(datas) > 1:
            log.info(
                "Comprovante com %d datas distintas: data do reembolso "
                "continua pendente (%s)",
                len(datas), ", ".join(datas[:4]),
            )
        return dados

    dados["data_reembolso"] = datas[0]
    estados["data_reembolso"] = CAMPO_OK
    dados["estados"] = estados
    log.info(
        "Data do reembolso resgatada do texto (unica data): %s", datas[0],
    )
    return dados


'''


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def texto_de(arq):
    suf = arq.suffix.lower()
    if suf == ".pdf":
        try:
            import fitz
            doc = fitz.open(str(arq))
            bruto = "\n".join(pg.get_text() for pg in doc)
            doc.close()
            if len(bruto.strip()) >= getattr(config, "OCR_MIN_CHARS_PDF", 80):
                return bruto
        except Exception:
            pass
    cmd = getattr(config, "TESSERACT_CMD", None)
    if not cmd:
        return ""
    try:
        import fitz
        import pytesseract
        from PIL import Image
        pytesseract.pytesseract.tesseract_cmd = str(cmd)
        lingua = getattr(config, "TESSERACT_LANG", "por")
        if suf == ".pdf":
            doc = fitz.open(str(arq))
            partes = []
            for pg in list(doc)[:2]:
                pix = pg.get_pixmap(dpi=getattr(config, "OCR_DPI", 300))
                img = Image.frombytes(
                    "RGB", [pix.width, pix.height], pix.samples
                )
                partes.append(pytesseract.image_to_string(img, lang=lingua))
            doc.close()
            return "\n".join(partes)
        return pytesseract.image_to_string(Image.open(str(arq)), lang=lingua)
    except Exception:
        return ""


def medir():
    """Conta quantas INCOMPLETA com data pendente tem 0, 1 ou 2+ datas."""
    alvos = [
        r for r in db.listar()
        if r.get("status") == "INCOMPLETA"
        and r.get("caminho_comp_cliente")
        and "Data do reembolso" in str(r.get("motivo_incompleta") or "")
    ]
    print("INCOMPLETA com data_reembolso pendente:", len(alvos))
    print()

    uma, varias, nenhuma, ilegiveis = [], [], [], []
    for i, reg in enumerate(alvos, 1):
        remessa = reg.get("numero_remessa")
        arq = resolver(reg["caminho_comp_cliente"], remessa)
        if arq is None:
            ilegiveis.append((remessa, "arquivo sumiu"))
            continue
        bruto = texto_de(arq)
        if not bruto.strip():
            ilegiveis.append((remessa, "sem texto extraivel"))
            continue
        datas = []
        for dia, mes, ano in RE_DATA.findall(bruto):
            d, m, a = int(dia), int(mes), int(ano)
            if a < 100:
                a += 2000
            if 1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100:
                normal = "%02d/%02d/%d" % (d, m, a)
                if normal not in datas:
                    datas.append(normal)
        if len(datas) == 1:
            uma.append((remessa, datas[0], arq.name))
        elif len(datas) > 1:
            varias.append((remessa, datas, arq.name))
        else:
            nenhuma.append((remessa, arq.name))
        if i % 15 == 0:
            print("  processadas %d/%d" % (i, len(alvos)))

    print()
    print("  exatamente 1 data  :", len(uma), "<- destravam com o patch")
    print("  2+ datas           :", len(varias), "(ambiguo, continua pendente)")
    print("  nenhuma data       :", len(nenhuma))
    print("  ilegiveis/sem texto:", len(ilegiveis))
    print()
    if uma:
        print("  amostra das que destravam:")
        for remessa, data, nome in uma[:10]:
            print("    %-18s %s  %s" % (remessa, data, nome[:34]))
    if varias:
        print()
        print("  amostra das ambiguas (nao serao tocadas):")
        for remessa, datas, nome in varias[:6]:
            print("    %-18s %s  %s"
                  % (remessa, ", ".join(datas[:4]), nome[:30]))
    return len(uma)


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pipeline.py nao esta nesta pasta.")
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_resgatar_data_unica" in src:
        print("já aplicado: pipeline.py tem _resgatar_data_unica")
        return False
    for exigido in ("TipoDoc", "CAMPO_OK"):
        if exigido not in src:
            raise SystemExit("ABORTADO: %s nao encontrado em pipeline.py" % exigido)

    ancora_fn = "def _extrair_documento(item: dict) -> dict:"
    if src.count(ancora_fn) != 1:
        raise SystemExit("ABORTADO: ancora de _extrair_documento nao e unica")

    i = src.index(ancora_fn)
    src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]

    antigo = (
        '    return {\n'
        '        "caminho": caminho,\n'
        '        "tipo": tipo,\n'
        '        "confianca": item["confianca"],'
    )
    novo = (
        '    dados = _resgatar_data_unica(tipo, dados)\n'
        '\n'
        '    return {\n'
        '        "caminho": caminho,\n'
        '        "tipo": tipo,\n'
        '        "confianca": item["confianca"],'
    )
    if src.count(antigo) != 1:
        raise SystemExit(
            "ABORTADO: ancora do return de _extrair_documento nao bate (%d)"
            % src.count(antigo)
        )
    src = src.replace(antigo, novo, 1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(
        src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8")
    )
    print("pipeline.py gravado")
    print("backup:", BACKUP)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    print("=" * 74)
    print("MEDICAO")
    print("=" * 74)
    recuperaveis = medir()

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar o patch.")
        return

    print()
    print("=" * 74)
    print("PATCH")
    print("=" * 74)
    aplicar()
    print()
    print("Recuperaveis na proxima rodada:", recuperaveis)


if __name__ == "__main__":
    main()
