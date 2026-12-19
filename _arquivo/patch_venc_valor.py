"""Resgata vencimento com rotulo partido e valor com ponto decimal.

DOIS DEFEITOS DE EXTRACAO, MEDIDOS NO ACERVO

1. VENCIMENTO
   Guias do DARE RR chegam com o rotulo quebrado pelo OCR: "Venci mento".
   A data esta no texto (16/09/2026), mas a busca por rotulo nao casa.
   Regra: se a guia nao tem data_vencimento e o texto traz a palavra
   vencimento (inteira ou partida), usa a maior data do documento.
   A maior data e o vencimento nesses casos. Fica registrado no log.

2. VALOR EM FORMATO AMERICANO
   Cinco comprovantes da familia 181705 trazem "R$ 307.66". O extrator
   espera "307,66" e devolve nao lido. Regra: converte o valor com ponto
   decimal e so aceita se ele corroborar o pago pela Jadlog ou a guia.

Ambos rodam em pipeline.py, antes de conferir_remessa. Nao mexe no
pdf_reader.

USO
    python patch_venc_valor.py             # so mede
    python patch_venc_valor.py --aplicar   # grava
"""
import argparse
import ast
import re
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

ALVO = Path("pipeline.py")
BACKUP = Path("pipeline_antes_venc_valor.py.bak")

RE_VENC = re.compile(r"venci\s*mento", re.IGNORECASE)
RE_DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
RE_REAL = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*\.\d{2})")

HELPERS = '''
# ---------------------------------------------------------------------------
# RESGATE DE VENCIMENTO E DE VALOR COM PONTO DECIMAL
#
# 1. VENCIMENTO: guias do DARE RR chegam com o rotulo quebrado pelo OCR
#    ("Venci mento"). A data esta no texto, mas a busca por rotulo nao casa.
#    Se a guia nao tem data_vencimento e o texto traz a palavra vencimento,
#    usa a maior data do documento - que nesses casos e o proprio
#    vencimento (as outras sao emissao e referencia).
#
# 2. VALOR: a familia 181705 traz "R$ 307.66", com ponto decimal. O
#    extrator espera virgula e devolve nao lido. O valor so e aceito se
#    corroborar o pago pela Jadlog ou o valor da guia.
# ---------------------------------------------------------------------------

_RE_VENC = re.compile(r"venci\\s*mento", re.IGNORECASE)
_RE_DATA_BR = re.compile(r"\\b(\\d{1,2})[/.-](\\d{1,2})[/.-](\\d{2,4})\\b")
_RE_REAL_PONTO = re.compile(r"R\\$\\s*(\\d{1,3}(?:\\.\\d{3})*\\.\\d{2})")


def _datas_br(texto):
    """Datas validas e distintas do texto, em ordem de aparicao."""
    vistas = []
    for dia, mes, ano in _RE_DATA_BR.findall(texto or ""):
        d, m, a = int(dia), int(mes), int(ano)
        if a < 100:
            a += 2000
        if not (1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100):
            continue
        normal = "%02d/%02d/%d" % (d, m, a)
        if normal not in vistas:
            vistas.append(normal)
    return vistas


def _real_para_float(bruto):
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


def _resgatar_vencimento(doc):
    """Preenche data_vencimento quando o rotulo veio partido."""
    if doc.get("tipo") != TipoDoc.GUIA:
        return False
    campos = doc.get("campos") or {}
    estados = doc.get("estados") or {}
    if campos.get("data_vencimento"):
        return False
    texto = campos.get("texto") or ""
    if not texto or not _RE_VENC.search(texto):
        return False
    datas = _datas_br(texto)
    if not datas:
        return False
    escolhida = max(datas, key=lambda d: (d[6:], d[3:5], d[:2]))
    campos["data_vencimento"] = escolhida
    estados["data_vencimento"] = CAMPO_OK
    log.info(
        "Vencimento resgatado do rotulo partido: %s (datas no texto: %s)",
        escolhida, ", ".join(datas),
    )
    return True


def _resgatar_valor_ponto(doc, referencias):
    """Preenche valor_reembolso impresso como R$ 307.66."""
    if doc.get("tipo") != TipoDoc.COMP_CLIENTE:
        return False
    campos = doc.get("campos") or {}
    estados = doc.get("estados") or {}
    if campos.get("valor_reembolso"):
        return False
    if estados.get("valor_reembolso") == CAMPO_OK:
        return False
    texto = campos.get("texto") or ""
    if not texto:
        return False
    for bruto in _RE_REAL_PONTO.findall(texto):
        valor = _real_para_float(bruto)
        if valor is None:
            continue
        if _corrobora(valor, referencias):
            campos["valor_reembolso"] = valor
            estados["valor_reembolso"] = CAMPO_OK
            log.info(
                "Valor resgatado em formato com ponto: R$ %s -> %.2f",
                bruto, valor,
            )
            return True
    return False


def _resgatar_campos(documentos):
    """Aplica os resgates que dependem do texto bruto."""
    referencias = _referencias_valor(documentos)
    for doc in documentos:
        if doc.get("erro"):
            continue
        _resgatar_vencimento(doc)
        _resgatar_valor_ponto(doc, referencias)


'''

ANTIGO_CHAMADA = """    # 3) Conferir
    conferencia = conferir_remessa(documentos)"""

NOVO_CHAMADA = """    # 3) Resgates que dependem do texto bruto, depois da extracao
    _resgatar_campos(documentos)

    # 4) Conferir
    conferencia = conferir_remessa(documentos)"""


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
    return ""


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def medir():
    incompletas = [r for r in db.listar() if r.get("status") == "INCOMPLETA"]

    venc = []
    for reg in incompletas:
        if "Vencimento" not in str(reg.get("motivo_incompleta") or ""):
            continue
        arq = resolver(reg.get("caminho_guia") or "", reg.get("numero_remessa"))
        if arq is None:
            continue
        bruto = texto_de(arq)
        if not bruto or not RE_VENC.search(bruto):
            continue
        datas = []
        for dia, mes, ano in RE_DATA.findall(bruto):
            d, m, a = int(dia), int(mes), int(ano)
            if a < 100:
                a += 2000
            if 1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100:
                n = "%02d/%02d/%d" % (d, m, a)
                if n not in datas:
                    datas.append(n)
        if datas:
            escolhida = max(datas, key=lambda x: (x[6:], x[3:5], x[:2]))
            venc.append((reg.get("numero_remessa"), escolhida, datas, arq.name))

    valor = []
    for reg in incompletas:
        if "Valor do reembolso" not in str(reg.get("motivo_incompleta") or ""):
            continue
        arq = resolver(
            reg.get("caminho_comp_cliente") or "", reg.get("numero_remessa")
        )
        if arq is None:
            continue
        bruto = texto_de(arq)
        if not bruto:
            continue
        g = num(reg.get("valor_guia")) or num(reg.get("valor_pago_jadlog"))
        for bruto_valor in RE_REAL.findall(bruto):
            s = bruto_valor
            if re.fullmatch(r"\d+\.\d{2}", s):
                v = round(float(s), 2)
            else:
                ultimo = s.rfind(".")
                v = round(float(re.sub(r"\D", "", s[:ultimo]) + "." + s[ultimo + 1:]), 2) if ultimo > 0 else None
            if v is not None and g is not None and abs(v - g) <= 0.02:
                valor.append((reg.get("numero_remessa"), v, g, arq.name))
                break

    print("=" * 74)
    print("MEDICAO")
    print("=" * 74)
    print("  INCOMPLETA:", len(incompletas))
    print()
    print("  vencimento resgatavel (rotulo presente no texto):", len(venc))
    for remessa, escolhida, datas, nome in venc[:12]:
        print("    %-18s -> %s  (no texto: %s)  %s"
              % (remessa, escolhida, ", ".join(datas[:4]), nome[:26]))
    if len(venc) > 12:
        print("    ... e mais", len(venc) - 12)
    print()
    print("  valor em formato com ponto, batendo com a guia:", len(valor))
    for remessa, v, g, nome in valor:
        print("    %-18s R$ %9.2f (guia %9.2f)  %s"
              % (remessa, v, g, nome[:26]))
    return len(venc), len(valor)


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pipeline.py nao esta nesta pasta.")
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_resgatar_campos" in src:
        print("ja aplicado: pipeline.py tem _resgatar_campos")
        return False
    for exigido in ("_corrobora", "_referencias_valor", "TipoDoc", "CAMPO_OK", "\nimport re\n"):
        if exigido not in src:
            raise SystemExit("ABORTADO: %s nao encontrado em pipeline.py" % exigido)

    ancora_fn = "def _extrair_documento(item: dict) -> dict:"
    if src.count(ancora_fn) != 1:
        raise SystemExit("ABORTADO: ancora de _extrair_documento nao e unica")
    i = src.index(ancora_fn)
    src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]

    if src.count(ANTIGO_CHAMADA) != 1:
        raise SystemExit(
            "ABORTADO: ancora de conferir_remessa nao bate (%d ocorrencia(s))"
            % src.count(ANTIGO_CHAMADA)
        )
    src = src.replace(ANTIGO_CHAMADA, NOVO_CHAMADA, 1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pipeline.py gravado")
    print("backup:", BACKUP)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    n_venc, n_valor = medir()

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
    print("Recuperaveis na proxima rodada: %d (vencimento) + %d (valor)"
          % (n_venc, n_valor))


if __name__ == "__main__":
    main()
