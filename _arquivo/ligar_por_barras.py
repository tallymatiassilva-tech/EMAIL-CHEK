"""Liga comprovante Jadlog a guia pelo codigo de barras. LE SOMENTE.

DESCOBERTA
    O campo nosso_numero do comprovante Jadlog guarda os 44 digitos da
    linha digitavel, nao so o nosso numero. Os ULTIMOS 11 digitos sao o
    nosso numero do titulo, que e o mesmo numero_guia da guia.

        guia         numero_guia = 00026380982
        comprovante  ...999000026380982  -> ultimos 11 = 00026380982

    Por isso a comparacao anterior falhou: comparava 44 digitos com 11.

O QUE FAZ
    1. le cada arquivo de cada pasta e mostra o tipo classificado
       (revela tambem por que um comprovante pode ter desaparecido)
    2. extrai os ultimos 11 e 12 digitos do codigo de barras
    3. procura no banco a remessa cujo numero_guia casa com essa cauda
    4. diz se o comprovante e desta remessa ou de outra

USO
    python ligar_por_barras.py
"""
import sys
from pathlib import Path

import database as db
from config import TipoDoc
from document_classifier import classificar
from pdf_reader import extrair_por_tipo

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import logging
    for _n in ("", "ocr", "classifier", "pdf_reader", "pipeline"):
        logging.getLogger(_n).setLevel(logging.ERROR)
except Exception:
    pass

CASOS = [
    "10087182446053",
    "18121605216946",
    "18156000695572",
    "18193600333593",
    "18198100377662",
    "18236200491051",
    "18249200617464",
    "18252200234120",
]


def digitos(v):
    if not v:
        return ""
    return "".join(c for c in str(v) if c.isdigit())


def cauda(v, n):
    d = digitos(v)
    return d[-n:] if len(d) >= n else ""


def donas(numero):
    """Remessas cujo numero_guia termina com este numero."""
    if not numero:
        return []
    with db.cursor() as c:
        c.execute(
            "SELECT numero_remessa, numero_guia, valor_guia, status, tomador "
            "FROM reembolsos WHERE numero_guia LIKE ? ORDER BY numero_remessa",
            ("%" + numero,),
        )
        return [dict(x) for x in c.fetchall()]


def main():
    for rem in CASOS:
        reg = db.buscar_por_remessa(rem)
        print()
        print("=" * 84)
        if not reg:
            print("%s  NAO ENCONTRADA" % rem)
            continue
        print("%s   %s" % (rem, (reg.get("tomador") or "")[:44]))
        print("  banco: status %s | guia R$ %s | numero_guia %s"
              % (reg.get("status"),
                 reg.get("valor_guia"),
                 reg.get("numero_guia") or "-"))

        pasta = Path(reg.get("caminho_guia") or "").parent
        if not pasta.is_dir():
            print("  pasta nao encontrada: %s" % pasta)
            continue

        achou_desta = []
        achou_outra = []

        for f in sorted(pasta.iterdir()):
            if not f.is_file() or f.name.startswith("."):
                continue
            try:
                tipo, conf = classificar(f)
            except Exception as e:
                print("  %-38s ERRO classificar: %s" % (f.name[:38], e))
                continue
            if tipo in (TipoDoc.PLANILHA,):
                continue

            if tipo == TipoDoc.GUIA:
                dados = extrair_por_tipo(f, tipo)
                ng = digitos(dados.get("numero_guia"))
                marca = ""
                if ng and digitos(reg.get("numero_guia")) == ng:
                    marca = "  <- guia desta"
                print("  GUIA        %-34s numero %-14s valor %-10s%s"
                      % (f.name[:34], ng or "-",
                         dados.get("valor_guia") or "-", marca))
                continue

            if tipo == TipoDoc.COMP_JADLOG:
                dados = extrair_por_tipo(f, tipo)
                barra = dados.get("nosso_numero")
                d = digitos(barra)
                c11 = cauda(d, 11)
                c12 = cauda(d, 12)
                print("  COMP JADLOG %-34s valor %-10s barras %d dig"
                      % (f.name[:34], dados.get("valor_pago_jadlog") or "-",
                         len(d)))
                print("              ultimos 11: %s" % (c11 or "-"))
                if c12 and c12 != c11:
                    print("              ultimos 12: %s" % c12)

                alvo = None
                for cand in (c11, c12):
                    if not cand:
                        continue
                    ds = donas(cand)
                    if ds:
                        alvo = ds
                        break
                if not alvo:
                    print("              dona: nenhuma remessa com essa cauda")
                    continue
                for o in alvo[:3]:
                    mesma = str(o["numero_remessa"]) == rem
                    rotulo = "DESTA REMESSA" if mesma else "OUTRA REMESSA"
                    print("              dona: %s  %-14s R$ %-10s %s  [%s]"
                          % (o["numero_remessa"], o["numero_guia"] or "",
                             o["valor_guia"], o["status"], rotulo))
                    if mesma:
                        achou_desta.append(f.name)
                    else:
                        achou_outra.append((f.name, o["numero_remessa"]))
                continue

            print("  %-12s %-34s (tipo inesperado)"
                  % (str(tipo)[:12], f.name[:34]))

        print()
        if achou_desta:
            print("  OK: %d comprovante(s) com barras desta remessa"
                  % len(achou_desta))
        if achou_outra:
            print("  VINCULO TROCADO:")
            for nome, dona in achou_outra:
                print("     %s  pertence a %s" % (nome, dona))
        if not achou_desta and not achou_outra:
            print("  nenhum comprovante ligado por barras")


if __name__ == "__main__":
    main()
