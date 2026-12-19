# sincronizar.py
# Sincroniza uma baixa com o Excel local e com a planilha do Google.
#
# CHAMADO POR
#   telas/baixas.py, logo depois do UPDATE, via apos_baixa().
#
# REGRA
#   NUNCA levanta excecao. O UPDATE no banco ja aconteceu; falha de Excel
#   ou de Drive nao pode desfaze-lo nem derrubar a tela.
#
# ETAPAS
#   1. export_excel.exportar()   -> grava o .xlsx em PASTA_EXPORTACAO
#   2. planilha_drive.gravar()   -> reescreve a aba inteira a partir de A1
#
# USO
#   python sincronizar.py
#   python sincronizar.py --so-excel
#   python sincronizar.py --so-drive

import sys


def _etapa_excel():
    from export_excel import exportar

    return str(exportar())


def _etapa_drive():
    import planilha_drive as pdv

    df = pdv.do_banco()
    return pdv.gravar(df)


def apos_baixa(excel=True, drive=True):
    """Roda as etapas pedidas e devolve o resultado. Nunca levanta."""
    r = {"ok": True, "excel": None, "drive": None, "erros": []}
    if excel:
        try:
            r["excel"] = _etapa_excel()
        except Exception as e:
            r["erros"].append("Excel: %s: %s" % (type(e).__name__, e))
    if drive:
        try:
            r["drive"] = _etapa_drive()
        except Exception as e:
            r["erros"].append("Drive: %s: %s" % (type(e).__name__, e))
    r["ok"] = not r["erros"]
    return r


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    so_excel = "--so-excel" in sys.argv
    so_drive = "--so-drive" in sys.argv
    res = apos_baixa(
        excel=so_excel or not so_drive,
        drive=so_drive or not so_excel,
    )

    print("=" * 70)
    print("SINCRONIZACAO")
    print("=" * 70)
    print("  excel : %s" % (res["excel"] or "nao gerado"))
    print("  drive : %s" % (
        "%d linha(s)" % res["drive"] if res["drive"] is not None
        else "nao enviado"))
    print("  ok    : %s" % res["ok"])
    for e in res["erros"]:
        print("  ERRO  : %s" % e)
