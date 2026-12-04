"""Patch final: vencimento restrito, valor com ponto e layout desligado.

TRES MUDANCAS EM pipeline.py

1. VENCIMENTO
   Guias do DARE RR chegam com o rotulo partido pelo OCR ("Venci mento").
   A data esta no texto, mas a busca por rotulo nao casa. Regra restrita:
   aceita somente quando existe UMA unica data distinta nas 3 linhas
   seguintes a uma ocorrencia do rotulo. Com duas ou mais, nada muda -
   ambiguidade nao vira dado.

2. VALOR EM FORMATO AMERICANO
   A familia 181705 traz "R$ 307.66". O valor so e aceito quando bate
   com o pago pela Jadlog ou com o valor da guia.

3. APRENDER LAYOUT DESLIGADO
   A gravacao para de rodar. O cache continua sendo lido na classificacao,
   mas o acervo nao cresce mais. Para religar, troque APRENDER_LAYOUT
   para True.

USO
    python patch_final.py             # mede, nao grava
    python patch_final.py --aplicar   # mede e grava
"""
import argparse
import ast
import re
from pathlib import Path

import config
import database as db
from config import PASTA_ANEXOS_PADRAO

ALVO = Path("pipeline.py")
BACKUP = Path("pipeline_antes_patch_final.py.bak")

RE_DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
RE_VENC = re.compile(r"venci\s*mento|\bvenc\b", re.IGNORECASE)
RE_REAL = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*\.\d{2})")

HELPERS = '''
# ---------------------------------------------------------------------------
# RESGATES QUE DEPENDEM DO TEXTO BRUTO
#
# 1. VENCIMENTO
#    Guias do DARE RR chegam com o rotulo partido pelo OCR ("Venci mento").
#    A data esta no texto, mas a busca por rotulo nao casa. Regra restrita:
#    aceita somente quando ha UMA unica data distinta nas 3 linhas seguintes
#    a uma ocorrencia do rotulo. Com duas ou mais, nada muda: ambiguidade
#    nao vira dado.
#
# 2. VALOR EM FORMATO AMERICANO
#    A familia 181705 traz "R$ 307.66". O valor so e aceito quando bate com
#    o pago pela Jadlog ou com o valor da guia.
# ---------------------------------------------------------------------------

_RE_VENC_CTX = re.compile(r"venci\\s*mento|\\bvenc\\b", re.IGNORECASE)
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


def _vencimento_por_contexto(texto):
    """Datas que aparecem junto do rotulo de vencimento."""
    linhas = (texto or "").splitlines()
    achadas = []
    for i, linha in enumerate(linhas):
        if not _RE_VENC_CTX.search(linha):
            continue
        for j in range(i, min(len(linhas), i + 4)):
            for data in _datas_br(linhas[j]):
                if data not in achadas:
                    achadas.append(data)
    return achadas


def _numero_pf(valor):
    """Converte para float sem estourar."""
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _bate_pf(valor, referencias):
    """Diz se o valor bate com alguma referencia."""
    a = _numero_pf(valor)
    if a is None:
        return False
    for referencia in referencias or ():
        b = _numero_pf(referencia)
        if b is not None and abs(a - b) <= TOLERANCIA_VALOR:
            return True
    return False


def _referencias_pf(documentos):
    """Pago pela Jadlog e valor da guia, para comparacao."""
    referencias = []
    for tipo, campo in (
        (TipoDoc.COMP_JADLOG, "valor_pago_jadlog"),
        (TipoDoc.GUIA, "valor_guia"),
    ):
        for doc in documentos:
            if doc.get("tipo") != tipo:
                continue
            valor = _numero_pf((doc.get("campos") or {}).get(campo))
            if valor is not None:
                referencias.append(valor)
                break
    return referencias


def _real_ponto_para_float(bruto):
    """Converte 307.66 ou 1.234.56 para float."""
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
    candidatas = _vencimento_por_contexto(campos.get("texto") or "")
    if len(candidatas) != 1:
        if len(candidatas) > 1:
            log.info(
                "Vencimento ambiguo no texto (%s): continua pendente",
                ", ".join(candidatas[:4]),
            )
        return False
    campos["data_vencimento"] = candidatas[0]
    estados["data_vencimento"] = CAMPO_OK
    log.info("Vencimento resgatado pelo contexto do rotulo: %s", candidatas[0])
    return True


def _resgatar_valor_ponto(doc, referencias):
    """Preenche valor_reembolso impresso como R$ 307.66."""
    if doc.get("tipo") != TipoDoc.COMP_CLIENTE:
        return False
    campos = doc.get("campos") or {}
    estados = doc.get("estados") or {}
    if campos.get("valor_reembolso"):
        return False
    for bruto in _RE_REAL_PONTO.findall(campos.get("texto") or ""):
        valor = _real_ponto_para_float(bruto)
        if valor is None or not _bate_pf(valor, referencias):
            continue
        campos["valor_reembolso"] = valor
        estados["valor_reembolso"] = CAMPO_OK
        log.info("Valor resgatado com ponto decimal: R$ %s -> %.2f", bruto, valor)
        return True
    return False


def _resgatar_campos(documentos):
    """Aplica os resgates depois da extracao, antes da conferencia."""
    referencias = _referencias_pf(documentos)
    for doc in documentos:
        if doc.get("erro"):
            continue
        _resgatar_vencimento(doc)
        _resgatar_valor_ponto(doc, referencias)


'''

ANTIGO_CONFERIR = """    # 3) Conferir
    conferencia = conferir_remessa(documentos)"""

NOVO_CONFERIR = """    # 3) Resgates que dependem do texto bruto
    _resgatar_campos(documentos)

    # 4) Conferir
    conferencia = conferir_remessa(documentos)"""

ANTIGO_LAYOUT = """    # 5) Aprender layout
    for doc in documentos:
        _aprender_layout(doc)"""

NOVO_LAYOUT = """    # 5) Aprender layout - desligado por APRENDER_LAYOUT
    if APRENDER_LAYOUT:
        for doc in documentos:
            _aprender_layout(doc)"""

ANTIGO_LOG = 'log = get_logger("pipeline")'

NOVO_LOG = '''log = get_logger("pipeline")

# Gravacao de layout desligada: o acervo crescia sem efeito pratico, porque
# buscar_layout nao tem chamador na extracao e a classificacao nao mudou em
# 182 documentos avaliados. Para religar, troque para True.
APRENDER_LAYOUT = False'''


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def texto_de(arq):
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


def datas_de(texto):
    vistas = []
    for dia, mes, ano in RE_DATA.findall(texto or ""):
        d, m, a = int(dia), int(mes), int(ano)
        if a < 100:
            a += 2000
        if 1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100:
            n = "%02d/%02d/%d" % (d, m, a)
            if n not in vistas:
                vistas.append(n)
    return vistas


def venc_contexto(texto):
    linhas = (texto or "").splitlines()
    achadas = []
    for i, linha in enumerate(linhas):
        if not RE_VENC.search(linha):
            continue
        for j in range(i, min(len(linhas), i + 4)):
            for data in datas_de(linhas[j]):
                if data not in achadas:
                    achadas.append(data)
    return achadas


def medir():
    incompletas = [r for r in db.listar() if r.get("status") == "INCOMPLETA"]

    print("=" * 74)
    print("1. VENCIMENTO")
    print("=" * 74)

    aceitos, ambiguos, sem = [], [], []
    for reg in incompletas:
        if "Vencimento" not in str(reg.get("motivo_incompleta") or ""):
            continue
        remessa = reg.get("numero_remessa")
        arq = resolver(reg.get("caminho_guia") or "", remessa)
        if arq is None:
            sem.append((remessa, "guia nao localizada", arq))
            continue
        texto = texto_de(arq)
        if not texto:
            sem.append((remessa, "sem texto", arq))
            continue
        ctx = venc_contexto(texto)
        if len(ctx) == 1:
            aceitos.append((remessa, ctx[0], datas_de(texto), arq.name))
        elif len(ctx) > 1:
            ambiguos.append((remessa, ctx, arq.name))
        else:
            sem.append((remessa, "rotulo ausente", arq))

    print("  aceitos (uma unica data junto do rotulo):", len(aceitos))
    for remessa, data, todas, nome in aceitos[:15]:
        print("    %-18s %s  (no doc: %-34s) %s"
              % (remessa, data, ", ".join(todas[:4]), nome[:24]))
    if len(aceitos) > 15:
        print("    ... e mais", len(aceitos) - 15)

    print()
    print("  ambiguos (ficam pendentes):", len(ambiguos))
    for remessa, ctx, nome in ambiguos[:8]:
        print("    %-18s %s  %s"
              % (remessa, ", ".join(ctx[:4]), nome[:24]))

    print()
    print("  sem data junto do rotulo:", len(sem))

    print()
    print("=" * 74)
    print("2. VALOR COM PONTO DECIMAL")
    print("=" * 74)

    valores = []
    for reg in incompletas:
        if "Valor do reembolso" not in str(reg.get("motivo_incompleta") or ""):
            continue
        remessa = reg.get("numero_remessa")
        arq = resolver(reg.get("caminho_comp_cliente") or "", remessa)
        if arq is None:
            continue
        texto = texto_de(arq)
        if not texto:
            continue
        g = reg.get("valor_guia") or reg.get("valor_pago_jadlog")
        try:
            g = round(float(g), 2)
        except (TypeError, ValueError):
            continue
        for bruto in RE_REAL.findall(texto):
            s = bruto
            if re.fullmatch(r"\d+\.\d{2}", s):
                v = round(float(s), 2)
            else:
                ultimo = s.rfind(".")
                if ultimo <= 0:
                    continue
                inteiro = re.sub(r"\D", "", s[:ultimo])
                v = round(float(inteiro + "." + s[ultimo + 1:]), 2)
            if abs(v - g) <= 0.02:
                valores.append((remessa, v, g, arq.name))
                break

    print("  aceitos:", len(valores))
    for remessa, v, g, nome in valores:
        print("    %-18s R$ %9.2f (guia %9.2f)  %s"
              % (remessa, v, g, nome[:24]))

    return len(aceitos), len(valores)


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pipeline.py nao esta nesta pasta.")

    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    for exigido, motivo in (
        ("\nimport re\n", "import re nao encontrado"),
        ("TOLERANCIA_VALOR", "TOLERANCIA_VALOR nao importado"),
        ("TipoDoc", "TipoDoc nao importado"),
        ("CAMPO_OK", "CAMPO_OK nao importado"),
    ):
        if exigido not in src:
            raise SystemExit("ABORTADO: " + motivo)

    trocas, falhas = [], []

    def trocar(nome, antigo, novo):
        nonlocal src
        n = src.count(antigo)
        if n != 1:
            falhas.append("%s: %d ocorrencia(s), esperado 1" % (nome, n))
            return
        src = src.replace(antigo, novo, 1)
        trocas.append(nome)

    if "_resgatar_campos" in src:
        print("resgates: ja aplicados, pulando")
    else:
        ancora = "def _extrair_documento(item: dict) -> dict:"
        if src.count(ancora) != 1:
            falhas.append("ancora de _extrair_documento nao e unica")
        else:
            i = src.index(ancora)
            src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]
            trocas.append("helpers de resgate")
        trocar("chamada de _resgatar_campos", ANTIGO_CONFERIR, NOVO_CONFERIR)

    if "APRENDER_LAYOUT" in src:
        print("layout: ja desligado, pulando")
    else:
        trocar("constante APRENDER_LAYOUT", ANTIGO_LOG, NOVO_LOG)
        trocar("guarda do layout", ANTIGO_LAYOUT, NOVO_LAYOUT)

    if falhas:
        print()
        print("PATCH NAO APLICADO")
        for f in falhas:
            print("  -", f)
        print()
        print("trocas que deram certo antes de parar:", ", ".join(trocas) or "nenhuma")
        raise SystemExit(1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    print()
    print("trocas aplicadas:")
    for t in trocas:
        print("  -", t)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pipeline.py gravado")
    print("backup:", BACKUP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    n_venc, n_valor = medir()

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar.")
        return

    print()
    print("=" * 74)
    print("PATCH")
    print("=" * 74)
    aplicar()
    print()
    print("Recuperaveis: %d de vencimento + %d de valor" % (n_venc, n_valor))


if __name__ == "__main__":
    main()
