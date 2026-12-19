"""Fecha o status da 18249200615464 depois da resolucao manual.

POR QUE
    A remessa foi corrigida a mao: valor_guia e valor_pago_jadlog agora sao
    32,92. Mas o status ficou em DIVERGENCIA_VALOR, do diagnostico anterior,
    e ela aparece na fila de revisao sem ter divergencia nenhuma.

    O caso, como voce explicou: o comprovante de R$ 75,56 paga duas guias e a
    segunda nao vem especificada no documento. A parte desta remessa e
    R$ 32,92, igual a guia. Situacao isolada, tratada manualmente.

GUARDA
    So aplica se guia e pago conferirem. Se nao conferirem, recusa - marcar
    como resolvida esconderia uma divergencia real.

USO
    python marcar_resolvida.py            # mostra, nao grava
    python marcar_resolvida.py --aplicar
"""
import argparse
from datetime import datetime

import database as db
from config import Status

REMESSA = "18249200615464"
NOVO_STATUS = Status.REVISAO
MOTIVO = (
    "Resolvida manualmente em 04/12/2026: o comprovante de R$ 75,56 paga "
    "duas guias e a segunda nao vem especificada no documento. A parte "
    "desta remessa e R$ 32,92, igual a guia. Caso isolado."
)
COLUNAS = (
    "numero_remessa", "status", "valor_guia", "valor_pago_jadlog",
    "motivo_incompleta", "cliente", "caminho_guia", "caminho_comp_jadlog",
)


def estado():
    with db.cursor() as cur:
        cur.execute(
            "SELECT %s FROM reembolsos WHERE numero_remessa = ?"
            % ", ".join(COLUNAS),
            (REMESSA,),
        )
        linha = cur.fetchone()
    return dict(linha) if linha else None


def tem_coluna(nome):
    with db.cursor() as cur:
        cur.execute("PRAGMA table_info(reembolsos)")
        return nome in {r["name"] for r in cur.fetchall()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    r = estado()
    if not r:
        raise SystemExit("remessa %s nao encontrada no banco" % REMESSA)

    print("=" * 70)
    print("ESTADO ATUAL")
    print("=" * 70)
    for k in ("numero_remessa", "status", "cliente", "valor_guia",
              "valor_pago_jadlog", "motivo_incompleta"):
        print("  %-20s %r" % (k, r.get(k)))

    vg, vp = r.get("valor_guia"), r.get("valor_pago_jadlog")
    print()
    if vg is None or vp is None:
        print("  ABORTADO: guia ou pago nulo. Nao ha como confirmar nada.")
        raise SystemExit(1)

    bate = abs(float(vg) - float(vp)) <= 0.02
    print("  guia %8.2f" % float(vg))
    print("  pago %8.2f" % float(vp))
    print("  conferem :", bate)

    if not bate:
        print()
        print("  ABORTADO: os valores nao conferem. Marcar como resolvida")
        print("  esconderia uma divergencia real. Nada foi gravado.")
        raise SystemExit(1)

    if r.get("status") == NOVO_STATUS:
        print()
        print("  ja esta em %s - nada a fazer" % NOVO_STATUS)
        return

    print()
    print("  vai para :", NOVO_STATUS)
    print("  motivo   :", MOTIVO)

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar.")
        return

    campos = {"status": NOVO_STATUS, "motivo_incompleta": MOTIVO}
    if tem_coluna("data_atualizacao"):
        campos["data_atualizacao"] = datetime.now().isoformat(timespec="seconds")

    with db.cursor() as cur:
        cur.executemany  # noqa - placeholder para deixar claro o alvo
        cur.execute(
            "UPDATE reembolsos SET %s WHERE numero_remessa = ?"
            % ", ".join("%s = ?" % k for k in campos),
            list(campos.values()) + [REMESSA],
        )

    print()
    print("=" * 70)
    print("CONFERENCIA")
    print("=" * 70)
    d = estado()
    print("  status           :", d.get("status"))
    print("  motivo           :", d.get("motivo_incompleta"))
    print("  valor_guia       :", d.get("valor_guia"))
    print("  valor_pago_jadlog:", d.get("valor_pago_jadlog"))


if __name__ == "__main__":
    main()
