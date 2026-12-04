"""Faz a extracao consultar o layout memorizado.

A PONTE QUE FALTAVA
    layout_cache.gravar_layout ja gravava; buscar_layout existia e nao tinha
    chamador. Este patch chama a leitura em extrair_por_tipo, antes de
    _montar_estados, para os campos vazios.

QUANDO APLICA
    1. campo vazio - nunca sobrescreve leitura boa
    2. layout existente para tipo + hash do formato
    3. taxa_acerto >= TAXA_MINIMA_CACHE
    4. regra no formato "rotulo:<regex>|<estrategia>"
    5. valor aprovado na validacao do campo

COMO MARCA
    Grava "cache:<regra>". Como nao comeca com "fallback:", o campo sai
    CAMPO_OK. Para exigir conferencia humana, troque por "fallback:cache:"
    em _aplicar_layout_cache.

USO
    python patch_ponte_cache.py            # mede
    python patch_ponte_cache.py --aplicar  # grava
"""
import argparse
import ast
import json
import re
from pathlib import Path

import config
import database as db
import layout_cache
from config import PASTA_ANEXOS_PADRAO, TipoDoc

ALVO = Path("pdf_reader.py")
BACKUP = Path("pdf_reader_antes_ponte.py.bak")

ANCORA_FN = "def extrair_por_tipo(caminho: Path, tipo: str) -> dict:"
ANCORA_ESTADOS = "    estados = _montar_estados(campos, rotulo_log)"

NOVA_ESTADOS = """    # Antes de fechar os estados: usa o layout memorizado para os campos
    # que a extracao normal nao conseguiu ler.
    _aplicar_layout_cache(tipo, texto, campos, rotulo_log)

    estados = _montar_estados(campos, rotulo_log)"""

# --- validacao e execucao de regra (versao usada na medicao) ----------------

RE_ESTRATEGIA = re.compile(
    r"^(?P<regra>.*)\|(?P<est>mesma_linha|linha_\d+|bloco_posicao_\d+)$"
)
RE_MOEDA = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}")
RE_DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
RE_CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")


def valor_valido(campo, bruto):
    if not bruto:
        return None
    if campo.startswith("valor"):
        achado = RE_MOEDA.search(bruto)
        if not achado:
            return None
        try:
            v = float(achado.group(0).replace(".", "").replace(",", "."))
        except ValueError:
            return None
        return round(v, 2) if 0 < v < 1000000 else None
    if campo.startswith("data"):
        for dia, mes, ano in RE_DATA.findall(bruto):
            d, m, a = int(dia), int(mes), int(ano)
            if a < 100:
                a += 2000
            if 1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100:
                return "%02d/%02d/%d" % (d, m, a)
        return None
    if "cnpj" in campo:
        achado = RE_CNPJ.search(bruto)
        if not achado:
            return None
        digitos = re.sub(r"\D", "", achado.group(0))
        return digitos if len(digitos) == 14 else None
    return None


def executar_regra(texto, campo, regra):
    achado = RE_ESTRATEGIA.match(regra or "")
    if not achado:
        return None
    regex, estrategia = achado.group("regra"), achado.group("est")
    if not regex.startswith("rotulo:"):
        return None
    padrao = regex[len("rotulo:"):]
    if not padrao:
        return None

    linhas = (texto or "").splitlines()
    for i, linha in enumerate(linhas):
        casou = re.search(padrao, linha, re.IGNORECASE)
        if not casou:
            continue
        if estrategia == "mesma_linha":
            v = valor_valido(campo, linha[casou.end():])
            if v is None:
                v = valor_valido(campo, linha)
            if v is not None:
                return v
            continue
        por_linha = re.fullmatch(r"linha_(\d+)", estrategia)
        if por_linha:
            j = i + int(por_linha.group(1))
            if 0 <= j < len(linhas):
                v = valor_valido(campo, linhas[j])
                if v is not None:
                    return v
            continue
        por_bloco = re.fullmatch(r"bloco_posicao_(\d+)", estrategia)
        if por_bloco and campo.startswith("valor"):
            posicao = int(por_bloco.group(1))
            valores = []
            for j in range(i, min(len(linhas), i + 4)):
                valores.extend(RE_MOEDA.findall(linhas[j]))
            if posicao < len(valores):
                return valor_valido(campo, valores[posicao])
    return None


def consulta_cache(tipo, texto):
    h = layout_cache.calcular_hash(texto)
    if not h:
        return None, None, None
    with db.cursor() as cur:
        cur.execute(
            "SELECT campos_json, taxa_acerto FROM layout_treinado "
            "WHERE tipo_documento=? AND hash_layout=?",
            (tipo, h),
        )
        row = cur.fetchone()
    if not row:
        return h, None, None
    try:
        return h, json.loads(row["campos_json"]), (row["taxa_acerto"] or 0)
    except Exception:
        return h, None, None


HELPERS = r'''
# ---------------------------------------------------------------------------
# LEITURA DO LAYOUT MEMORIZADO
#
# layout_cache.gravar_layout ja gravava e buscar_layout existia sem chamador:
# o app acumulava receita que ninguem executava. Esta ponte fecha o ciclo,
# com guardas: campo vazio, layout existente, taxa minima, regra reconhecida
# e valor aprovado na validacao.
#
# O pipe separa o regex da estrategia, mas o regex pode conter pipe proprio
# ((?:pagamento|vencimento)). Por isso o split ancora nas estrategias
# conhecidas, em vez de cortar no primeiro pipe.
# ---------------------------------------------------------------------------

_CAMPOS_POR_TIPO = {
    TipoDoc.GUIA: ("valor_guia", "data_vencimento", "numero_guia", "cnpj"),
    TipoDoc.COMP_JADLOG: ("valor_pago_jadlog", "data_pagamento_jadlog"),
    TipoDoc.COMP_CLIENTE: ("valor_reembolso", "data_reembolso", "cnpj_pagador"),
}

_RE_ESTRATEGIA = re.compile(
    r"^(?P<regra>.*)\|(?P<est>mesma_linha|linha_\d+|bloco_posicao_\d+)$"
)
_RE_MOEDA = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}")
_RE_DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b")
_RE_CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")


def _valor_valido(campo, bruto):
    if not bruto:
        return None
    if campo.startswith("valor"):
        achado = _RE_MOEDA.search(bruto)
        if not achado:
            return None
        try:
            valor = float(achado.group(0).replace(".", "").replace(",", "."))
        except ValueError:
            return None
        return round(valor, 2) if 0 < valor < 1000000 else None
    if campo.startswith("data"):
        for dia, mes, ano in _RE_DATA.findall(bruto):
            d, m, a = int(dia), int(mes), int(ano)
            if a < 100:
                a += 2000
            if 1 <= d <= 31 and 1 <= m <= 12 and 2000 <= a <= 2100:
                return "%02d/%02d/%d" % (d, m, a)
        return None
    if "cnpj" in campo:
        achado = _RE_CNPJ.search(bruto)
        if not achado:
            return None
        digitos = re.sub(r"\D", "", achado.group(0))
        return digitos if len(digitos) == 14 else None
    return None


def _aplicar_regra(texto, campo, regra):
    achado = _RE_ESTRATEGIA.match(regra or "")
    if not achado:
        return None
    regex, estrategia = achado.group("regra"), achado.group("est")
    if not regex.startswith("rotulo:"):
        return None
    padrao = regex[len("rotulo:"):]
    if not padrao:
        return None

    linhas = (texto or "").splitlines()
    for i, linha in enumerate(linhas):
        casou = re.search(padrao, linha, re.IGNORECASE)
        if not casou:
            continue
        if estrategia == "mesma_linha":
            valor = _valor_valido(campo, linha[casou.end():])
            if valor is None:
                valor = _valor_valido(campo, linha)
            if valor is not None:
                return valor
            continue
        por_linha = re.fullmatch(r"linha_(\d+)", estrategia)
        if por_linha:
            j = i + int(por_linha.group(1))
            if 0 <= j < len(linhas):
                valor = _valor_valido(campo, linhas[j])
                if valor is not None:
                    return valor
            continue
        por_bloco = re.fullmatch(r"bloco_posicao_(\d+)", estrategia)
        if por_bloco and campo.startswith("valor"):
            posicao = int(por_bloco.group(1))
            valores = []
            for j in range(i, min(len(linhas), i + 4)):
                valores.extend(_RE_MOEDA.findall(linhas[j]))
            if posicao < len(valores):
                return _valor_valido(campo, valores[posicao])
            continue
    return None


def _aplicar_layout_cache(tipo, texto, campos, rotulo_log):
    """Preenche campo vazio usando o layout memorizado deste formato."""
    if not texto or not tipo:
        return

    candidatos = [
        c for c in _CAMPOS_POR_TIPO.get(tipo, ()) if campos.get(c) in (None, "")
    ]
    if not candidatos:
        return

    try:
        minimo = layout_cache.TAXA_MINIMA_CACHE
        h = layout_cache.calcular_hash(texto)
        regras = layout_cache.buscar_layout(tipo, texto)
        taxa = None
        if regras is not None:
            with db.cursor() as cur:
                cur.execute(
                    "SELECT taxa_acerto FROM layout_treinado "
                    "WHERE tipo_documento=? AND hash_layout=?",
                    (tipo, h),
                )
                linha = cur.fetchone()
            if linha:
                taxa = linha["taxa_acerto"] or 0
    except Exception as e:
        log.debug("Cache de layout indisponivel: %s", e)
        return

    if not regras:
        return
    if taxa is not None and taxa < minimo:
        log.debug("Layout %s hash=%s ignorado: acerto %.1f < %.0f",
                  tipo, h, taxa, minimo)
        return

    for campo in candidatos:
        regra = regras.get(campo)
        if not regra:
            continue
        valor = _aplicar_regra(texto, campo, regra)
        if valor is None:
            continue
        campos[campo] = valor
        rotulo_log[campo] = "cache:" + regra
        log.info("Cache de layout: %s = %s (%s)", campo, valor, regra[:46])


'''

CAMPOS_MEDICAO = (
    ("valor_reembolso", "caminho_comp_cliente", TipoDoc.COMP_CLIENTE, "Valor do reembolso"),
    ("data_reembolso", "caminho_comp_cliente", TipoDoc.COMP_CLIENTE, "Data do reembolso"),
    ("valor_guia", "caminho_guia", TipoDoc.GUIA, "Valor da guia"),
    ("data_vencimento", "caminho_guia", TipoDoc.GUIA, "Vencimento"),
    ("valor_pago_jadlog", "caminho_comp_jadlog", TipoDoc.COMP_JADLOG, "Valor pago"),
)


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


def medir(limite=30):
    print("=" * 76)
    print("1. ACERVO DE LAYOUTS")
    print("=" * 76)
    layouts = layout_cache.listar_layouts() or []
    if not layouts:
        print("  nenhum layout gravado")
    for lay in layouts:
        print("  %-38s acerto %5.1f  conf %4s"
              % (str(lay.get("nome_layout"))[:38],
                 float(lay.get("taxa_acerto") or 0),
                 lay.get("confirmacoes")))
    print("  TAXA_MINIMA_CACHE:", layout_cache.TAXA_MINIMA_CACHE)

    print()
    print("=" * 76)
    print("2. INCOMPLETA: A CACHE RESOLVERIA?")
    print("=" * 76)
    alvos = [r for r in db.listar() if r.get("status") == "INCOMPLETA"]
    print("  INCOMPLETA na base:", len(alvos))
    print("  avaliando ate %d campos" % limite)
    print()

    total = resolvidos = sem_layout = taxa_baixa = sem_valor = sem_texto = 0
    hashes = set()

    for reg in alvos:
        if total >= limite:
            break
        remessa = reg.get("numero_remessa")
        motivo = str(reg.get("motivo_incompleta") or "")

        alvo = None
        for campo, chave, tipo, legivel in CAMPOS_MEDICAO:
            if legivel in motivo:
                alvo = (campo, chave, tipo)
                break
        if alvo is None:
            continue

        campo, chave, tipo = alvo
        arq = resolver(reg.get(chave) or "", remessa)
        if arq is None:
            continue
        texto = texto_de(arq)
        if not texto:
            sem_texto += 1
            continue

        total += 1
        h, regras, taxa = consulta_cache(tipo, texto)
        hashes.add(h)

        if not regras:
            sem_layout += 1
            print("  %-18s %-16s SEM LAYOUT  hash %s  (%s)"
                  % (remessa, campo, h, arq.name[:24]))
            continue
        if taxa is not None and taxa < layout_cache.TAXA_MINIMA_CACHE:
            taxa_baixa += 1
            print("  %-18s %-16s taxa %.0f abaixo do minimo" % (remessa, campo, taxa))
            continue
        regra = regras.get(campo)
        if not regra:
            sem_layout += 1
            print("  %-18s %-16s layout sem regra para o campo" % (remessa, campo))
            continue

        valor = executar_regra(texto, campo, regra)
        if valor is None:
            sem_valor += 1
            print("  %-18s %-16s regra nao produziu valor  [%s]"
                  % (remessa, campo, regra[:44]))
        else:
            resolvidos += 1
            print("  %-18s %-16s -> %-12s  [%s]"
                  % (remessa, campo, str(valor), regra[:44]))

    print()
    print("  campos avaliados      :", total)
    print("  resolvidos pela cache :", resolvidos)
    print("  sem layout/sem regra  :", sem_layout)
    print("  taxa abaixo do minimo :", taxa_baixa)
    print("  regra sem valor       :", sem_valor)
    print("  sem texto             :", sem_texto)
    print("  hashes distintos      :", len(hashes), "em", total, "documentos")
    return resolvidos


def aplicar():
    if not ALVO.is_file():
        raise SystemExit("ABORTADO: pdf_reader.py nao esta nesta pasta.")
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_aplicar_layout_cache" in src:
        print("ja aplicado: pdf_reader.py tem _aplicar_layout_cache")
        return False
    for exigido, motivo in (("import re", "import re ausente"),
                            (ANCORA_FN, "ancora de extrair_por_tipo ausente")):
        if exigido not in src:
            raise SystemExit("ABORTADO: " + motivo)
    if src.count(ANCORA_ESTADOS) != 1:
        raise SystemExit("ABORTADO: ancora de _montar_estados nao e unica (%d)"
                         % src.count(ANCORA_ESTADOS))

    i = src.index(ANCORA_FN)
    src = src[:i] + HELPERS.lstrip("\n") + "\n" + src[i:]
    src = src.replace(ANCORA_ESTADOS, NOVA_ESTADOS, 1)

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if BACKUP.exists():
        print("backup ja existe, mantendo:", BACKUP)
    else:
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("pdf_reader.py gravado | backup:", BACKUP)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--limite", type=int, default=30)
    a = ap.parse_args()

    medir(a.limite)

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar.")
        return

    print()
    print("=" * 76)
    print("PATCH")
    print("=" * 76)
    aplicar()
    print()
    print("Confira:")
    print("  python -c \"import pdf_reader as p; print(hasattr(p, '_aplicar_layout_cache'))\"")


if __name__ == "__main__":
    main()
