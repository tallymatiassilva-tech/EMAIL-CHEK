"""Corrige campos de valor gravados como texto no banco.

CAUSA
    Versao anterior do pdf_reader gravou o rotulo do PDF no campo de
    valor ('Valor da guia', 'Pago pela Jadlog'). O extrator atual le
    certo, mas o banco guarda o valor velho.

O QUE FAZ
    1. varre a base atras de valor_guia, valor_pago_jadlog e
       valor_reembolso_cliente que nao sao numero
    2. para cada um, rele o PDF correspondente
    3. mostra o valor atual e o que a releitura encontrou
    4. com --aplicar, grava apenas onde a releitura achou numero valido

O QUE NAO FAZ
    nao altera status, nao mexe em motivo_incompleta, nao toca em
    documento que nao releu com sucesso

USO
    python corrigir_valor_banco.py            # dry-run
    python corrigir_valor_banco.py --aplicar  # grava
"""

import sys
from datetime import datetime
from pathlib import Path

import config
import database as db
from document_classifier import classificar
from pdf_reader import extrair_por_tipo

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv

CAMPOS = (
    ("valor_guia", "caminho_guia", "valor_guia"),
    ("valor_pago_jadlog", "caminho_comp_jadlog", "valor_pago_jadlog"),
    ("valor_reembolso_cliente", "caminho_comp_cliente", "valor_reembolso"),
)


def numero(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def sujos():
    with db.cursor() as c:
        c.execute(
            "SELECT numero_remessa, status, valor_guia, valor_pago_jadlog, "
            "valor_reembolso_cliente, caminho_guia, caminho_comp_jadlog, "
            "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa"
        )
        regs = [dict(x) for x in c.fetchall()]
    achados = []
    for r in regs:
        for campo, _, _ in CAMPOS:
            v = r.get(campo)
            if v in (None, ""):
                continue
            if numero(v) is None:
                achados.append((r, campo))
    return achados


def reler(caminho, campo_leitura):
    p = Path(caminho or "")
    if not p.is_file():
        return None, "arquivo nao encontrado"
    try:
        tipo, _ = classificar(p)
        dados = extrair_por_tipo(p, tipo)
    except Exception as e:
        return None, "falha na leitura: %s" % e
    return dados.get(campo_leitura), "ok"


def main():
    achados = sujos()
    if not achados:
        print("nada a corrigir: todos os campos de valor sao numericos.")
        return

    print("=" * 74)
    print("%d campo(s) com texto no lugar de valor" % len(achados))
    print("=" * 74)

    plano = []
    for r, campo in achados:
        rem = r["numero_remessa"]
        atual = r.get(campo)
        caminho = None
        leitura = None
        for c, arq, lk in CAMPOS:
            if c == campo:
                caminho = r.get(arq)
                leitura = lk
        novo, obs = reler(caminho, leitura)
        num = numero(novo)
        print()
        print("  remessa %s" % rem)
        print("     campo   : %s" % campo)
        print("     no banco: %r" % (atual,))
        print("     do PDF  : %r  (%s)" % (novo, obs))
        if num is None:
            print("     acao    : NAO corrigir (releitura nao produziu numero)")
        else:
            print("     acao    : gravar %.2f" % num)
            plano.append((rem, campo, num))

    print()
    print("=" * 74)
    print(
        "total a gravar: %d campo(s) em %d remessa(s)"
        % (len(plano), len({p[0] for p in plano}))
    )

    if not plano:
        print("nada gravavel. Nada foi alterado.")
        return

    if not APLICAR:
        print("\nDRY-RUN. Nada foi gravado. Use --aplicar")
        return

    bkp = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
    bkp.mkdir(parents=True, exist_ok=True)
    destino = bkp / "reembolsos_antes_valor.db"
    import shutil

    shutil.copy2(Path(config.DB_PATH), destino)
    print("\nbackup do banco: %s" % destino)

    with db.cursor() as c:
        for rem, campo, num in plano:
            c.execute(
                "UPDATE reembolsos SET %s = ?, data_atualizacao = ? "
                "WHERE numero_remessa = ?" % campo,
                (num, datetime.now().isoformat(timespec="seconds"), rem),
            )
    print("gravado: %d campo(s)" % len(plano))
    print()
    print("rode de novo para confirmar que nao sobra nada:")
    print("  python corrigir_valor_banco.py")


if __name__ == "__main__":
    main()
