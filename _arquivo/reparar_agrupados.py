"""Repara remessas que compartilham o mesmo comprovante do cliente.

Um comprovante unico pode quitar varias remessas (pagamento agrupado).
O motor grava o valor do documento em cada remessa do grupo, o que
infla o total na planilha e no dashboard. Este script redistribui o
valor por remessa e marca o grupo com trilha de auditoria.

Uso:
    python reparar_agrupados.py                  # so mostra (dry-run)
    python reparar_agrupados.py --aplicar        # grava
    python reparar_agrupados.py --aplicar --status PAGAMENTO_AGRUPADO

Somente grupos cuja soma das guias fecha com o valor do documento sao
reparados. Grupo que nao fecha e apenas listado, nunca alterado.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import database as db
from config import DB_PATH, PASTA_ANEXOS_PADRAO, Status

PADROES = (
    "comprovante_cliente_*.jpg", "comprovante_cliente_*.jpeg",
    "comprovante_cliente_*.png", "comprovante_cliente_*.pdf",
)
TOL = 0.02
CSV_SAIDA = Path("_reparo_agrupados.csv")


def achar_comprovante(pasta):
    for p in PADROES:
        achado = next(pasta.glob(p), None)
        if achado:
            return achado
    return None


def valor_alvo(reg):
    """Mesma cadeia usada por _combinacoes_validas.

    Nao usa valor_reembolso_cliente: no grupo ele guarda o total do
    documento, e usa-lo repetiria a inflacao.
    """
    for chave in ("valor_reembolso_esperado", "valor_pago_jadlog", "valor_guia"):
        v = reg.get(chave)
        if v is None:
            continue
        try:
            return round(float(v), 2)
        except (TypeError, ValueError):
            continue
    return None


def backup_banco():
    origem = Path(DB_PATH)
    if not origem.is_file():
        raise SystemExit("banco nao encontrado: " + str(origem))
    destino_dir = Path("backups")
    destino_dir.mkdir(exist_ok=True)
    destino = destino_dir / (
        "reparo_agrupados_%s.db" % datetime.now().strftime("%Y%m%d_%H%M%S")
    )
    src = sqlite3.connect(str(origem))
    dst = sqlite3.connect(str(destino))
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    return destino


def grupos():
    raiz = Path(PASTA_ANEXOS_PADRAO)
    por_hash = defaultdict(list)
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg or not reg.get("caminho_comp_cliente"):
            continue
        arq = achar_comprovante(pasta)
        if not arq:
            continue
        h = hashlib.sha256(arq.read_bytes()).hexdigest()
        por_hash[h].append((pasta.name, reg, arq))
    return por_hash


def analisar(itens):
    valores = [valor_alvo(r) for _, r, _ in itens]
    if any(v is None for v in valores):
        return None, "remessa do grupo sem valor de guia"

    soma = round(sum(valores), 2)
    docs = {
        round(float(r.get("valor_reembolso_cliente")), 2)
        for _, r, _ in itens
        if r.get("valor_reembolso_cliente") is not None
    }
    if len(docs) != 1:
        return None, "documento sem valor unico lido"
    doc = docs.pop()
    if abs(soma - doc) > TOL:
        return None, "soma %.2f nao fecha com o documento %.2f" % (soma, doc)

    data = next(
        (r.get("data_reembolso_cliente") for _, r, _ in itens
         if r.get("data_reembolso_cliente")),
        None,
    )

    propostas = []
    for (numero, reg, arq), parte in zip(itens, valores):
        propostas.append(
            {
                "remessa": numero,
                "arquivo": arq.name,
                "status_anterior": reg.get("status"),
                "score_anterior": reg.get("score") or 0,
                "valor_antes": reg.get("valor_reembolso_cliente"),
                "valor_depois": parte,
                "data": data,
            }
        )
    return {"doc": doc, "soma": soma, "data": data, "propostas": propostas}, "ok"


def aplicar(p, status_novo):
    agora = datetime.now().isoformat(timespec="seconds")
    with db.cursor() as cur:
        cur.execute(
            """UPDATE reembolsos
               SET status=?, valor_reembolso_cliente=?,
                   data_reembolso_cliente=?, motivo_incompleta=NULL,
                   data_atualizacao=?
               WHERE numero_remessa=?""",
            (status_novo, p["valor_depois"], p["data"], agora, p["remessa"]),
        )
        cur.execute(
            """INSERT INTO historico_conciliacao
               (numero_remessa, status_anterior, status_novo,
                score_anterior, score_novo, camada,
                valor_quitado, diferenca, motivo, criado_em)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                p["remessa"], p["status_anterior"], status_novo,
                p["score_anterior"], 95, "unica",
                p["valor_depois"], 0.0,
                "Reparo de pagamento agrupado: valor distribuido por remessa",
                agora,
            ),
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--status", default=Status.CONFERIDO)
    a = ap.parse_args()

    if a.status not in (Status.CONFERIDO, Status.AGRUPADO, Status.AGRUPADO_CONF):
        raise SystemExit("status invalido: " + str(a.status))

    por_hash = grupos()
    repetidos = {h: v for h, v in por_hash.items() if len(v) > 1}

    print("comprovantes unicos        :", len(por_hash))
    print("compartilhados por 2+ remessas:", len(repetidos))
    print("modo:", "APLICAR" if a.aplicar else "dry-run (nada sera gravado)")
    print()

    backup = None
    if a.aplicar and repetidos:
        backup = backup_banco()
        print("backup do banco:", backup)
        print()

    linhas = []
    ok = pulados = 0

    for h, itens in sorted(repetidos.items(), key=lambda x: -len(x[1])):
        res, motivo = analisar(itens)
        print("=" * 76)
        print("%s | %d remessas" % (itens[0][2].name[:52], len(itens)))
        print("=" * 76)

        if res is None:
            pulados += 1
            print("  PULADO:", motivo)
            print()
            continue

        ok += 1
        print("  documento %.2f | soma das guias %.2f | diferenca %.2f"
              % (res["doc"], res["soma"], abs(res["doc"] - res["soma"])))
        print("  data do reembolso:", res["data"])
        print()
        print("  %-18s %-22s %-12s %-12s"
              % ("REMESSA", "STATUS ANTES", "ANTES", "DEPOIS"))
        print("  " + "-" * 68)

        for p in res["propostas"]:
            print("  %-18s %-22s %-12s %-12s"
                  % (p["remessa"], p["status_anterior"],
                     p["valor_antes"], p["valor_depois"]))
            linhas.append([
                p["remessa"], res["aplicar"] if False else itens[0][2].name,
                p["status_anterior"], a.status,
                p["valor_antes"], p["valor_depois"], res["data"],
            ])

        if a.aplicar:
            for p in res["propostas"]:
                aplicar(p, a.status)
            print()
            print("  APLICADO em %d remessas" % len(res["propostas"]))
        print()

    if linhas:
        with CSV_SAIDA.open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([
                "remessa", "arquivo", "status_antes", "status_depois",
                "valor_antes", "valor_depois", "data",
            ])
            w.writerows(linhas)

        antes = sum(float(l[4] or 0) for l in linhas)
        depois = sum(float(l[5] or 0) for l in linhas)

    print("=" * 76)
    print("grupos reparaveis:", ok, "| pulados:", pulados)
    if linhas:
        print("total antes  : %.2f" % antes)
        print("total depois : %.2f" % depois)
        print("correcao     : %.2f" % (antes - depois))
        print("planilha     :", CSV_SAIDA.name)
    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar para gravar.")


if __name__ == "__main__":
    main()
