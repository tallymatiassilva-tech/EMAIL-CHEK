"""Patch do export_excel.py: coluna PAGAMENTO e abas de lote. v2

v2 - a ancora do preenchimento agora e uma linha so ("registros = db.listar()"),
que e unica no arquivo. A v1 dependia das linhas em branco em volta e nao
casava.

USO
    python patch_pagamento_excel.py            # mostra o que mudaria
    python patch_pagamento_excel.py --aplicar  # grava
"""
import shutil
import sys
from datetime import datetime
from pathlib import Path

ALVO = Path("export_excel.py")
APLICAR = "--aplicar" in sys.argv

COLUNAS_VELHO = '    ("nosso_numero_jadlog", "Nosso Número Jadlog", 34),\n]'
COLUNAS_NOVO = (
    '    ("nosso_numero_jadlog", "Nosso Número Jadlog", 34),\n'
    '    ("pagamento", "PAGAMENTO", 16),\n]'
)

ANCORA_EXPORTAR = "def exportar(caminho_destino: str | Path | None = None) -> Path:"

HELPER = '''def _mapa_pagamento() -> dict:
    """Numero de remessa -> rotulo de pagamento.

    LOTE n          a remessa esta em lote_remessas
    INDIVIDUAL      tem comprovante da Jadlog proprio
    AGUARDANDO      sem comprovante, esperando o reembolso do cliente
    SEM PAGAMENTO   sem lote e sem comprovante: falta leitura
    """
    mapa = {}
    try:
        with db.cursor() as cur:
            cur.execute("SELECT numero_remessa, lote_id FROM lote_remessas")
            for linha in cur.fetchall():
                r = dict(linha)
                mapa[str(r["numero_remessa"])] = "LOTE %s" % r["lote_id"]

            cur.execute(
                "SELECT numero_remessa, caminho_comp_jadlog, status "
                "FROM reembolsos"
            )
            for linha in cur.fetchall():
                r = dict(linha)
                chave = str(r["numero_remessa"])
                if chave in mapa:
                    continue
                if (r.get("caminho_comp_jadlog") or "").strip():
                    mapa[chave] = "INDIVIDUAL"
                elif str(r.get("status") or "").startswith("AGUARDANDO"):
                    mapa[chave] = "AGUARDANDO"
                else:
                    mapa[chave] = "SEM PAGAMENTO"
    except Exception as e:
        log.warning("Falha ao montar mapa de pagamento: %s", e)
    return mapa


'''

# v2 - ancora de UMA linha, sem depender de linhas em branco
PREENCHE_VELHO = "    registros = db.listar()\n"

PREENCHE_NOVO = (
    "    registros = db.listar()\n"
    "\n"
    "    # v4 - rotulo de pagamento: LOTE n, INDIVIDUAL, AGUARDANDO\n"
    "    # ou SEM PAGAMENTO. Vem do banco, em uma consulta so.\n"
    "    _pag = _mapa_pagamento()\n"
    "    for _r in registros:\n"
    '        _r["pagamento"] = _pag.get(\n'
    '            str(_r.get("numero_remessa")), "SEM PAGAMENTO"\n'
    "        )\n"
)

CORES_VELHO = (
    '    vermelho = PatternFill("solid", fgColor="FFC7CE")\n'
    '    amarelo = PatternFill("solid", fgColor="FFEB9C")\n'
    '    vermelho_forte = PatternFill("solid", fgColor="FF9999")'
)
CORES_NOVO = (
    '    vermelho = PatternFill("solid", fgColor="FFC7CE")\n'
    '    amarelo = PatternFill("solid", fgColor="FFEB9C")\n'
    '    vermelho_forte = PatternFill("solid", fgColor="FF9999")\n'
    '    verde = PatternFill("solid", fgColor="C6EFCE")'
)

RAMO_VELHO = (
    '            elif campo == "status":\n'
    "                if valor == Status.INCOMPLETA:\n"
    "                    cell.fill = amarelo"
)
RAMO_NOVO = (
    '            elif campo == "pagamento":\n'
    '                cell.alignment = Alignment(horizontal="center")\n'
    '                if str(valor).startswith("LOTE"):\n'
    "                    cell.fill = verde\n"
    '                elif valor == "AGUARDANDO":\n'
    "                    cell.fill = amarelo\n"
    '                elif valor == "SEM PAGAMENTO":\n'
    "                    cell.fill = vermelho\n"
    '            elif campo == "status":\n'
    "                if valor == Status.INCOMPLETA:\n"
    "                    cell.fill = amarelo"
)

SALVAR_VELHO = (
    "    wb.save(caminho_destino)\n"
    '    log.info("Exportado: %s (%d registros)", caminho_destino, len(registros))'
)
SALVAR_NOVO = (
    "    # v4 - abas Lotes e Lotes Detalhe. Se o modulo nao existir, a\n"
    "    # exportacao continua: so as abas nao sao criadas.\n"
    "    try:\n"
    "        from conciliar_lotes import criar_abas_lotes\n"
    "        criar_abas_lotes(wb)\n"
    "    except Exception as e:\n"
    '        log.warning("Abas de lote nao geradas: %s", e)\n'
    "\n"
    "    wb.save(caminho_destino)\n"
    '    log.info("Exportado: %s (%d registros)", caminho_destino, len(registros))'
)


def troca(t, velho, novo, rotulo, feitos):
    n = t.count(velho)
    if n == 1:
        feitos.append((rotulo, "aplicado"))
        return t.replace(velho, novo, 1)
    if n == 0 and novo in t:
        feitos.append((rotulo, "ja aplicado"))
        return t
    feitos.append((rotulo, "ANCORA NAO ENCONTRADA (%d)" % n))
    return t


def main():
    if not ALVO.is_file():
        raise SystemExit("arquivo nao encontrado: %s" % ALVO)

    txt = ALVO.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in txt else "\n"
    t = txt.replace("\r\n", "\n")
    feitos = []

    t = troca(t, COLUNAS_VELHO, COLUNAS_NOVO,
              "1. coluna PAGAMENTO em COLUNAS", feitos)

    if "def _mapa_pagamento()" in t:
        feitos.append(("2. funcao _mapa_pagamento", "ja aplicado"))
    elif t.count(ANCORA_EXPORTAR) == 1:
        t = t.replace(ANCORA_EXPORTAR, HELPER + ANCORA_EXPORTAR, 1)
        feitos.append(("2. funcao _mapa_pagamento", "aplicado"))
    else:
        feitos.append(("2. funcao _mapa_pagamento",
                       "ANCORA NAO ENCONTRADA (%d)" % t.count(ANCORA_EXPORTAR)))

    t = troca(t, PREENCHE_VELHO, PREENCHE_NOVO,
              "3. preenchimento do rotulo", feitos)
    t = troca(t, CORES_VELHO, CORES_NOVO, "4. cor verde", feitos)
    t = troca(t, RAMO_VELHO, RAMO_NOVO, "5. coloracao da coluna", feitos)
    t = troca(t, SALVAR_VELHO, SALVAR_NOVO, "6. abas de lote", feitos)

    print("=" * 70)
    for rotulo, estado in feitos:
        print("  %-34s %s" % (rotulo, estado))
    print("=" * 70)

    faltou = [r for r, e in feitos if "NAO ENCONTRADA" in e]
    if faltou:
        print("\nnada foi gravado. Rode este comando e cole a saida:")
        print('  Select-String -Path export_excel.py -Pattern "db.listar" '
              "-Context 3,3")
        return

    proposto = t.replace("\n", nl)
    try:
        compile(proposto, str(ALVO), "exec")
    except SyntaxError as e:
        raise SystemExit("proposta invalida, nada gravado: linha %s: %s"
                         % (e.lineno, e.msg))

    if not APLICAR:
        print("\nSINTAXE OK. Nada foi gravado. Use --aplicar")
        return

    d = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ALVO, d / ALVO.name)
    ALVO.write_bytes(proposto.encode("utf-8"))
    print("\ngravado. backup em %s" % d)


if __name__ == "__main__":
    main()
