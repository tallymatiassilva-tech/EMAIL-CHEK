"""Reprocessa INCOMPLETA com comprovante, poupando comprovantes compartilhados.

POR QUE POUPAR
    Comprovante compartilhado tem o valor do documento gravado em cada
    remessa. Reprocessar qualquer uma delas rele o mesmo PDF e devolve o
    valor cheio, reinflando o total. As remessas dos grupos compartilhados
    ficam de fora por deteccao de hash do arquivo.

USO
    python reprocessar_seguro.py                  # so lista os alvos
    python reprocessar_seguro.py --limite 5       # lista os 5 primeiros
    python reprocessar_seguro.py --aplicar --limite 5
    python reprocessar_seguro.py --aplicar
"""
import argparse
import collections
import hashlib
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import config
import database as db
import pipeline
from config import PASTA_ANEXOS_PADRAO

LIBERAM_COM_REGRA_VALOR = (
    "18110000429876", "18165701085510", "18110000420140",
    "10084331045610", "18203400179482", "18226901205824",
    "18110000431976", "18226901141285", "18115600331652",
    "18121604876318", "18165701145226", "18203400183576",
    "18165701089042", "18198100353520", "18165701142981",
)


def resolver(caminho, remessa):
    """Localiza o arquivo do comprovante a partir do caminho gravado."""
    p = Path(str(caminho))
    for c in (
        p,
        Path.cwd() / p,
        Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name,
    ):
        if c.is_file():
            return c
    return None


def caminho_banco():
    """Descobre o arquivo do banco sem depender de um nome fixo no config."""
    for nome in ("DB_PATH", "CAMINHO_BANCO", "DATABASE_PATH", "DB_FILE"):
        valor = getattr(config, nome, None)
        if valor:
            p = Path(str(valor))
            if p.is_file():
                return p
    for p in Path.cwd().glob("*.db"):
        try:
            con = sqlite3.connect(str(p))
            achou = con.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name='reembolsos'"
            ).fetchone()
            con.close()
        except Exception:
            continue
        if achou:
            return p
    return None


def backup_banco():
    origem = caminho_banco()
    if origem is None:
        raise SystemExit("ABORTADO: banco nao localizado para backup")
    destino_dir = Path("backups")
    destino_dir.mkdir(exist_ok=True)
    destino = destino_dir / (
        "antes_reprocessar_%s.db" % datetime.now().strftime("%Y%m%d_%H%M%S")
    )
    src = sqlite3.connect(str(origem))
    dst = sqlite3.connect(str(destino))
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    return destino


def grupos_compartilhados():
    """Agrupa remessas que apontam para o mesmo arquivo de comprovante."""
    grupos = defaultdict(list)
    for reg in db.listar():
        caminho = reg.get("caminho_comp_cliente")
        if not caminho:
            continue
        arq = resolver(caminho, reg.get("numero_remessa"))
        if arq is None:
            continue
        try:
            h = hashlib.sha256(arq.read_bytes()).hexdigest()
        except OSError:
            continue
        grupos[h].append(reg.get("numero_remessa"))
    return {h: v for h, v in grupos.items() if len(v) > 1}


def retrato():
    regs = db.listar()
    status = collections.Counter(r.get("status") for r in regs)
    total = sum(float(r.get("valor_reembolso_cliente") or 0) for r in regs)
    return status, round(total, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--limite", type=int, default=0)
    a = ap.parse_args()

    blocos = grupos_compartilhados()
    protegidas = {r for v in blocos.values() for r in v}

    print("=" * 74)
    print("COMPROVANTES COMPARTILHADOS (poupados)")
    print("=" * 74)
    if not blocos:
        print("  nenhum")
    for _, rems in blocos.items():
        print("  %2d remessas: %s" % (len(rems), ", ".join(sorted(rems))[:88]))
    print("  total poupado: %d" % len(protegidas))

    alvos = [
        r.get("numero_remessa")
        for r in db.listar()
        if r.get("status") == "INCOMPLETA"
        and r.get("caminho_comp_cliente")
        and r.get("numero_remessa") not in protegidas
    ]
    alvos.sort()

    print()
    print("=" * 74)
    print("ALVOS")
    print("=" * 74)
    print("  INCOMPLETA fora dos grupos:", len(alvos))

    no_lote = [x for x in LIBERAM_COM_REGRA_VALOR if x in set(alvos)]
    print("  das 15 que liberam com a regra de valor, estao no lote: %d"
          % len(no_lote))
    for x in no_lote:
        print("    ", x)
    faltando = [x for x in LIBERAM_COM_REGRA_VALOR if x not in set(alvos)]
    if faltando:
        print("  nao estao no lote (conferir por que):")
        for x in faltando:
            reg = db.buscar_por_remessa(x) or {}
            print("     %-18s %-16s comprovante: %s"
                  % (x, reg.get("status"),
                     "sim" if reg.get("caminho_comp_cliente") else "nao"))

    if a.limite:
        alvos = alvos[: a.limite]
        print()
        print("  limitado a:", len(alvos))

    if not alvos:
        print()
        print("  nada para reprocessar.")
        return

    if not a.aplicar:
        print()
        print("primeiros:", ", ".join(alvos[:10]))
        print()
        print("nada executado. Rode com --aplicar para gravar.")
        return

    bk = backup_banco()
    print()
    print("backup:", bk)

    antes_status, antes_total = retrato()
    ok = falhou = 0
    mudancas = []

    for i, numero in enumerate(alvos, 1):
        status_antes = (db.buscar_por_remessa(numero) or {}).get("status")
        try:
            res = pipeline.reprocessar(numero)
        except Exception as e:
            res = {"ok": False, "motivo": "%s: %s" % (type(e).__name__, e)}
        if res.get("ok"):
            ok += 1
        else:
            falhou += 1
        depois = db.buscar_por_remessa(numero) or {}
        mudancas.append((
            numero,
            status_antes,
            depois.get("status"),
            (res.get("motivo") or "")[:44],
        ))
        if i % 10 == 0 or i == len(alvos):
            print("  %d/%d" % (i, len(alvos)))

    depois_status, depois_total = retrato()

    print()
    print("=" * 74)
    print("RESULTADO")
    print("=" * 74)
    print("  reprocessadas: %d | falhas: %d" % (ok, falhou))
    print()
    print("  status antes:")
    for s, n in antes_status.most_common():
        print("    %-24s %4d" % (str(s) + ":", n))
    print("  status depois:")
    for s, n in depois_status.most_common():
        print("    %-24s %4d" % (str(s) + ":", n))
    print()
    print("  total antes : %.2f" % antes_total)
    print("  total depois: %.2f" % depois_total)
    print("  variacao    : %.2f" % (depois_total - antes_total))

    print()
    print("  mudancas de status:")
    mudou = False
    for numero, antes, depois, motivo in mudancas:
        if antes != depois:
            mudou = True
            print("    %-18s %-16s -> %-24s %s"
                  % (numero, antes, depois, motivo))
    if not mudou:
        print("    nenhuma")

    print()
    print("  falhas:")
    for numero, antes, depois, motivo in mudancas:
        if motivo and depois == antes:
            print("    %-18s %s" % (numero, motivo))


if __name__ == "__main__":
    main()
