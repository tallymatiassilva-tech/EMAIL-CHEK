"""Investiga o vinculo dos comprovantes Jadlog. LE SOMENTE.

Para cada caso, abre as pastas envolvidas e responde:
  1. quais arquivos existem em cada pasta
  2. quanto cada um declara de valor
  3. se o comprovante da origem e o MESMO arquivo (md5) que esta na
     pasta da dona, ou se sao arquivos diferentes
  4. se a pasta de origem tem outro comprovante com o valor da propria
     guia (o pipeline leu o errado por ordem alfabetica)

USO
    python investigar_vinculo.py           # le os PDFs
    python investigar_vinculo.py --rapido  # so nome, tamanho e md5
"""

import hashlib
import sys
from pathlib import Path

import config
import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

RAPIDO = "--rapido" in sys.argv
ROOT = Path(getattr(config, "PASTA_ANEXOS_PADRAO"))

# origem -> possiveis donas
CASOS = [
    ("10087182446053", ("10087182436886",)),
    ("18121605216946", ("18121605221656",)),
    ("18156000695572", ("18156000695588",)),
    ("18249200617464", ("18249200602898",)),
    ("18193600333593", ()),
]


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


def brl(v):
    return "-" if v is None else ("%.2f" % v).replace(".", ",")


def md5(p):
    h = hashlib.md5()
    try:
        with open(p, "rb") as fh:
            for bloco in iter(lambda: fh.read(65536), b""):
                h.update(bloco)
        return h.hexdigest()[:12]
    except OSError:
        return "erro"


def pasta(remessa):
    r = db.buscar_por_remessa(remessa)
    if r and r.get("caminho_guia"):
        return Path(r["caminho_guia"]).parent, r
    alvo = ROOT / remessa
    return (alvo if alvo.is_dir() else None), r


def valores(p):
    """Classifica e extrai. Devolve (tipo, {valor_guia/valor_pago_jadlog/
    valor_reembolso})."""
    if RAPIDO:
        return "?", {}
    try:
        from document_classifier import classificar
        from pdf_reader import extrair_por_tipo

        tipo, _ = classificar(p)
        dados = extrair_por_tipo(p, tipo)
    except Exception as e:
        return "erro: %s" % e, {}
    saida = {}
    for chave in ("valor_guia", "valor_pago_jadlog", "valor_reembolso"):
        v = num(dados.get(chave))
        if v is not None:
            saida[chave] = v
    return tipo, saida


def inventariar(rotulo, remessa):
    """Lista os arquivos de uma pasta. Devolve dict com os achados."""
    p, reg = pasta(remessa)
    print()
    print("  %s %s" % (rotulo, remessa))
    if reg:
        print(
            "     banco: status=%s  guia=%s  pago=%s"
            % (
                reg.get("status"),
                brl(num(reg.get("valor_guia"))),
                brl(num(reg.get("valor_pago_jadlog"))),
            )
        )
        print(
            "     comprovante gravado: %s"
            % (
                Path(reg["caminho_comp_jadlog"]).name
                if reg.get("caminho_comp_jadlog")
                else "(nenhum)"
            )
        )
    if p is None:
        print("     pasta NAO encontrada")
        return {"remessa": remessa, "arquivos": [], "reg": reg}
    arquivos = []
    for f in sorted(p.iterdir()):
        if not f.is_file():
            continue
        tipo, vals = valores(f)
        arquivos.append(
            {
                "nome": f.name,
                "tam": f.stat().st_size,
                "md5": md5(f),
                "tipo": tipo,
                "vals": vals,
            }
        )
        extra = ""
        for k, v in vals.items():
            extra += " %s=%s" % (k.replace("valor_", ""), brl(v))
        print(
            "     %-38s %8d  %s  %-22s%s"
            % (f.name[:38], f.stat().st_size, md5(f), str(tipo)[:22], extra)
        )
    return {"remessa": remessa, "pasta": p, "arquivos": arquivos, "reg": reg}


def analisar(origem, dona):
    print()
    print("=" * 76)
    print("CASO %s" % origem)
    print("=" * 76)
    o = inventariar("ORIGEM", origem)
    d = inventariar("DONA  ", dona) if dona else None

    guia_o = num((o["reg"] or {}).get("valor_guia"))
    guia_d = num((d["reg"] or {}).get("valor_guia")) if d else None

    # 1. a origem tem o proprio comprovante na pasta?
    print()
    proprios = [
        a for a in o["arquivos"] if guia_o is not None and guia_o in a["vals"].values()
    ]
    if proprios:
        print(
            "  ACHADO 1: a pasta de origem TEM arquivo com o valor da "
            "propria guia (R$ %s):" % brl(guia_o)
        )
        for a in proprios:
            print("     %s  %s" % (a["nome"], a["tipo"]))
    else:
        print("  ACHADO 1: nenhum arquivo na origem declara R$ %s" % brl(guia_o))

    # 2. a dona ja tem o proprio comprovante?
    if d:
        donos = [
            a
            for a in d["arquivos"]
            if guia_d is not None and guia_d in a["vals"].values()
        ]
        if donos:
            print("  ACHADO 2: a pasta da dona JA tem arquivo com R$ %s:" % brl(guia_d))
            for a in donos:
                print("     %s  %s" % (a["nome"], a["tipo"]))
        else:
            print(
                "  ACHADO 2: a pasta da dona NAO tem comprovante de R$ %s" % brl(guia_d)
            )

        # 3. arquivo identico nas duas pastas?
        hashes_d = {a["md5"] for a in d["arquivos"]}
        iguais = [a for a in o["arquivos"] if a["md5"] in hashes_d]
        print(
            "  ACHADO 3: %s"
            % (
                "arquivo IDENTICO nas duas pastas: "
                + ", ".join(a["nome"] for a in iguais)
                if iguais
                else "nenhum arquivo identico entre as pastas (md5 diferente)"
            )
        )

    # 4. veredito
    print()
    comp = (o["reg"] or {}).get("caminho_comp_jadlog")
    if comp:
        nome_comp = Path(comp).name
        pago = num((o["reg"] or {}).get("valor_pago_jadlog"))
        print(
            "  o pipeline gravou como comprovante: %s (R$ %s)" % (nome_comp, brl(pago))
        )
        meus = [a for a in o["arquivos"] if a["nome"] == nome_comp]
        if meus:
            m = meus[0]
            print(
                "  esse arquivo declara: %s"
                % ", ".join(
                    "%s=%s" % (k.replace("valor_", ""), brl(v))
                    for k, v in m["vals"].items()
                )
            )
            if guia_o is not None and guia_o not in m["vals"].values():
                print(
                    "  VEREDITO: o comprovante gravado nao corresponde a "
                    "guia desta remessa."
                )
                if proprios:
                    print(
                        "            e existe outro arquivo na MESMA pasta "
                        "que corresponde."
                    )
                    print(
                        "            causa: pipeline leu o arquivo errado "
                        "(ordem alfabetica)."
                    )
                else:
                    print(
                        "            e nao ha alternativa na pasta: o "
                        "arquivo provavelmente pertence a outra remessa."
                    )
            else:
                print("  VEREDITO: o comprovante gravado corresponde.")


def main():
    print("modo:", "rapido (sem ler PDF)" if RAPIDO else "completo")
    for origem, donas in CASOS:
        analisar(origem, donas[0] if donas else None)
    print()
    print("=" * 76)
    print("fim. rode sem --rapido para ver os valores extraidos de cada PDF.")
    print("=" * 76)


if __name__ == "__main__":
    main()
