"""Teste real: o nosso_numero do comprovante Jadlog identifica a guia?

LE SOMENTE. Nao altera banco, nao move arquivo. So grava cache de OCR.

O QUE TESTA, PARA CADA UMA DAS 8 REMESSAS DIVERGENTES
    A  nosso_numero do comprovante == numero_guia da guia (com variantes)
    B  nosso_numero do comprovante aparece no TEXTO da guia
    C  valor pago == valor da guia
    D  o nosso_numero casa com a guia de OUTRA remessa (vinculo trocado)

COMO LER
    A ou B OK na maioria  -> o numero do titulo serve de identificador
    so C OK               -> o unico criterio e o valor, que ja falhou
    campos vazios         -> a regex de nosso_numero nao esta lendo

USO
    python testar_nosso_numero.py
"""
import json
import sys
from pathlib import Path

import database as db
from config import TipoDoc
from pdf_reader import extrair_por_tipo

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import logging
    for _n in ("", "ocr", "classifier", "pdf_reader", "pipeline"):
        logging.getLogger(_n).setLevel(logging.WARNING)
except Exception:
    pass

CACHE = Path("cache_nn.json")
TOL = 0.01
MIN = 7

ALVOS = [
    "10087182446053",
    "18121605216946",
    "18156000695572",
    "18193600333593",
    "18198100377662",
    "18236200491051",
    "18249200617464",
    "18252200234120",
]

ETIQUETAS = {
    "10087182446053": "INNO LIFE",
    "18121605216946": "TERABYTE",
    "18156000695572": "MEGA KIDS",
    "18193600333593": "(sem tomador)",
    "18198100377662": "B2 ESPORTES",
    "18236200491051": "AL DE ALMEIDA",
    "18249200617464": "MARLON BONILHA",
    "18252200234120": "GMR STORE",
}


def num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except (TypeError, ValueError):
        return None


def digitos(v):
    if not v:
        return ""
    return "".join(c for c in str(v) if c.isdigit())


def variantes(s):
    out = {s}
    if len(s) > 1:
        out.add(s[:-1])
    if len(s) > 2:
        out.add(s[:-2])
    sem = s.lstrip("0")
    if sem:
        out.add(sem)
        if len(sem) > 1:
            out.add(sem[:-1])
    return set(x for x in out if len(x) >= MIN)


def mesmo(a, b):
    da, dd = digitos(a), digitos(b)
    if not da or not dd:
        return None
    if da == dd:
        return "exato"
    if variantes(da) & variantes(dd):
        return "tolerante"
    menor, maior = (da, dd) if len(da) <= len(dd) else (dd, da)
    if len(menor) >= MIN and menor in maior:
        return "contido"
    return None


def brl(v):
    return "-" if v is None else ("%.2f" % v).replace(".", ",")


def carregar_cache():
    if CACHE.is_file():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def gravar_cache(c):
    try:
        CACHE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def ler(caminho, tipo, cache):
    p = Path(caminho or "")
    if not p.is_file():
        return {"erro": "arquivo nao encontrado", "arquivo": p.name}
    chave = str(p)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0
    guardado = cache.get(chave)
    if guardado and abs(guardado.get("mtime", 0) - mtime) < 1:
        return guardado
    try:
        dados = extrair_por_tipo(p, tipo)
    except Exception as e:
        return {"erro": "%s: %s" % (type(e).__name__, e), "arquivo": p.name}
    item = {
        "mtime": mtime,
        "arquivo": p.name,
        "numero_guia": dados.get("numero_guia"),
        "valor_guia": num(dados.get("valor_guia")),
        "nosso_numero": dados.get("nosso_numero"),
        "valor_pago": num(dados.get("valor_pago_jadlog")),
        "texto": (dados.get("texto") or "")[:6000],
        "erro": None,
    }
    cache[chave] = item
    return item


def main():
    cache = carregar_cache()

    with db.cursor() as c:
        c.execute(
            "SELECT numero_remessa, numero_guia, valor_guia, "
            "valor_pago_jadlog, status, tomador, caminho_guia, "
            "caminho_comp_jadlog FROM reembolsos"
        )
        todos = [dict(x) for x in c.fetchall()]

    por_chave = {str(r["numero_remessa"]): r for r in todos}
    indice = {}
    for r in todos:
        ng = str(r.get("numero_guia") or "").strip()
        if ng:
            indice[str(r["numero_remessa"])] = ng

    print("remessas no banco: %d | com numero_guia indexado: %d"
          % (len(todos), len(indice)))
    print("=" * 80)

    ok_a = ok_b = ok_c = ok_d = 0
    sem_nn = 0
    lidos = 0

    for chave in ALVOS:
        reg = por_chave.get(chave)
        print()
        print("%s   %s" % (chave, ETIQUETAS.get(chave, "")))
        print("-" * 80)
        if not reg:
            print("  NAO ENCONTRADA no banco")
            continue

        guia = ler(reg.get("caminho_guia"), TipoDoc.GUIA, cache)
        comp = ler(reg.get("caminho_comp_jadlog"), TipoDoc.COMP_JADLOG, cache)

        if guia.get("erro"):
            print("  guia        : ERRO %s" % guia["erro"])
        else:
            print("  guia        : %-34s numero %-14s valor %s"
                  % (guia.get("arquivo", "")[:34],
                     guia.get("numero_guia") or "-",
                     brl(guia.get("valor_guia"))))
        if comp.get("erro"):
            print("  comp jadlog : ERRO %s" % comp["erro"])
        else:
            print("  comp jadlog : %-34s nosso  %-14s pago  %s"
                  % (comp.get("arquivo", "")[:34],
                     comp.get("nosso_numero") or "-",
                     brl(comp.get("valor_pago"))))
        print()

        nn = comp.get("nosso_numero")
        if not nn or not digitos(nn):
            sem_nn += 1
            print("  A numero_guia x nosso_numero : NAO TESTADO (nosso_numero vazio)")
            print("  B nosso_numero no texto      : NAO TESTADO")
        else:
            lidos += 1
            nv = mesmo(nn, guia.get("numero_guia"))
            if nv:
                ok_a += 1
                print("  A numero_guia x nosso_numero : OK (%s)" % nv)
            else:
                print("  A numero_guia x nosso_numero : NAO (%s x %s)"
                      % (digitos(nn), digitos(guia.get("numero_guia")) or "-"))

            texto_dig = digitos(guia.get("texto"))
            if digitos(nn) and digitos(nn) in texto_dig:
                ok_b += 1
                print("  B nosso_numero no texto      : OK (achado na guia)")
            else:
                frouxo = [v for v in variantes(digitos(nn))
                          if len(v) >= 8 and v in texto_dig]
                extra = (" (so variante: %s)" % frouxo[0]) if frouxo else ""
                print("  B nosso_numero no texto      : NAO%s" % extra)

        vg = num(guia.get("valor_guia"))
        vp = num(comp.get("valor_pago"))
        if vg is not None and vp is not None and abs(vg - vp) <= TOL:
            ok_c += 1
            print("  C valor pago x valor guia    : OK (%s)" % brl(vp))
        else:
            dif = None if (vg is None or vp is None) else round(vp - vg, 2)
            print("  C valor pago x valor guia    : NAO (dif %s)" % brl(dif))

        achados = []
        if nn and digitos(nn):
            for outra, ng in indice.items():
                if outra == chave:
                    continue
                nv = mesmo(nn, ng)
                if nv:
                    achados.append((outra, ng, nv))
        if achados:
            ok_d += 1
            print("  D casa com outra remessa     : SIM")
            for outra, ng, nv in achados[:3]:
                print("       -> %s  numero_guia %s (%s)" % (outra, ng, nv))
        else:
            print("  D casa com outra remessa     : nao")

    print()
    print("=" * 80)
    print("RESUMO")
    print("=" * 80)
    print("  casos testados             : %d" % len(ALVOS))
    print("  nosso_numero lido          : %d" % lidos)
    print("  nosso_numero vazio         : %d" % sem_nn)
    print("  A numero==numero_guia      : %d" % ok_a)
    print("  B numero no texto da guia  : %d" % ok_b)
    print("  C valor pago==valor guia   : %d" % ok_c)
    print("  D casa com outra remessa   : %d" % ok_d)

    print()
    if lidos == 0:
        print("  VEREDITO: nenhum nosso_numero foi lido.")
        print("  O problema esta na regex do pdf_reader, nao no vinculo.")
    elif ok_a + ok_b >= 6:
        print("  VEREDITO: o numero do titulo identifica a guia.")
        print("  O vinculo pode ser corrigido por numero, com seguranca.")
    elif ok_c >= 6:
        print("  VEREDITO: so o valor acerta. O numero do titulo NAO serve.")
        print("  Nao use o corrigir_pastas.py: o criterio cairia no valor.")
    else:
        print("  VEREDITO: inconclusivo. Nem numero nem valor identificam.")
        print("  Cole esta saida antes de decidir qualquer correcao.")

    gravar_cache(cache)
    print()
    print("cache: %s (%d arquivo(s))" % (CACHE.name, len(cache)))


if __name__ == "__main__":
    main()
