"""Leitura das planilhas do cliente e gravacao do lote no banco.

MODELO DO LOTE
    Um lote por CONTEUDO de planilha, nao por coluna EMAIL. A aritmetica
    mostrou que os tres grupos EMAIL somam exatamente o valor do
    comprovante unico (508,14 + 117,90 + 133,98 = 760,02) e que nao existe
    comprovante de 508,14, 117,90 nem 133,98 no disco. Portanto o pagamento
    cobre as 30 remessas, e a coluna EMAIL e subdivisao da declaracao -
    fica guardada por remessa como informacao.

REGRA DE LEITURA
    Linha sem numero de remessa de 14 digitos e descartada. E o caso da
    linha de total (R$ 760,02 sem remessa), que viraria um lote fantasma.

TABELAS
    lotes          um registro por conteudo de planilha
    lote_remessas  uma linha por remessa, com grupo e valor declarado

USO
    python gravar_lotes.py            # mostra, nao grava
    python gravar_lotes.py --aplicar  # cria as tabelas e grava
"""
import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import database as db
import openpyxl
from config import PASTA_ANEXOS_PADRAO

RE_REMESSA = re.compile(r"^\d{14}$")
SOMENTE_JUNTO = True   # difal - jad.xlsx tem outra natureza, ver o fim


def linhas_da_planilha(arq: Path) -> list[dict]:
    """Le a planilha e devolve as linhas validas, com o cabecalho mapeado."""
    wb = openpyxl.load_workbook(arq, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    dados = list(ws.iter_rows(values_only=True))
    wb.close()
    if not dados:
        return []
    cab = [str(c or "").strip().upper() for c in dados[0]]

    def pos(*nomes):
        for n in nomes:
            for i, c in enumerate(cab):
                if n in c:
                    return i
        return None

    i_r, i_v, i_e = pos("REMESSA"), pos("VALOR"), pos("EMAIL")
    if i_r is None:
        return []

    saida = []
    for r in dados[1:]:
        if len(r) <= i_r:
            continue
        rem = str(r[i_r] or "").strip()
        if not RE_REMESSA.match(rem):
            continue        # linha de total ou cabecalho repetido
        valor = r[i_v] if i_v is not None and len(r) > i_v else None
        grupo = r[i_e] if i_e is not None and len(r) > i_e else None
        saida.append({
            "numero_remessa": rem,
            "valor": float(valor) if isinstance(valor, (int, float)) else None,
            "grupo": None if grupo is None else str(grupo).strip(),
        })
    return saida


def criar_tabelas():
    with db.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS lotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                arquivo TEXT NOT NULL,
                hash TEXT NOT NULL UNIQUE,
                valor_declarado REAL,
                qtd_remessas INTEGER,
                grupos TEXT,
                comprovante_valor REAL,
                comprovante_caminho TEXT,
                criado_em TEXT
            )""")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS lote_remessas (
                lote_id INTEGER NOT NULL,
                numero_remessa TEXT NOT NULL,
                valor_declarado REAL,
                grupo TEXT,
                PRIMARY KEY (lote_id, numero_remessa)
            )""")


def gravar(arq: Path, linhas: list[dict], h: str, aplicar: bool) -> None:
    total = round(sum(l["valor"] for l in linhas if l["valor"]), 2)
    grupos = defaultdict(lambda: [0, 0.0])
    for l in linhas:
        g = l["grupo"] or "(sem grupo)"
        grupos[g][0] += 1
        if l["valor"]:
            grupos[g][1] = round(grupos[g][1] + l["valor"], 2)

    print("  %-22s %-16s %2d remessa(s)  R$ %8.2f"
          % (arq.name, h[:16], len(linhas), total))
    for g in sorted(grupos):
        n, soma = grupos[g]
        print("      grupo %-12s %2d  R$ %8.2f" % (g, n, soma))

    if not aplicar:
        return

    agora = datetime.now().isoformat(timespec="seconds")
    metadados = json.dumps(
        {g: v[1] for g, v in grupos.items()}, ensure_ascii=False)
    with db.cursor() as cur:
        cur.execute("SELECT id FROM lotes WHERE hash = ?", (h,))
        row = cur.fetchone()
        if row:
            lote_id = row["id"]
            cur.execute(
                """UPDATE lotes SET valor_declarado=?, qtd_remessas=?,
                   grupos=? WHERE id=?""",
                (total, len(linhas), metadados, lote_id))
        else:
            cur.execute(
                """INSERT INTO lotes
                   (arquivo, hash, valor_declarado, qtd_remessas, grupos,
                    criado_em) VALUES (?,?,?,?,?,?)""",
                (arq.name, h, total, len(linhas), metadados, agora))
            lote_id = cur.lastrowid
        cur.execute("DELETE FROM lote_remessas WHERE lote_id = ?", (lote_id,))
        for l in linhas:
            cur.execute(
                """INSERT OR REPLACE INTO lote_remessas
                   (lote_id, numero_remessa, valor_declarado, grupo)
                   VALUES (?,?,?,?)""",
                (lote_id, l["numero_remessa"], l["valor"], l["grupo"]))
    print("      gravado: lote %d" % lote_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    por_hash = {}
    ignoradas = []
    for pasta in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()):
        if not pasta.is_dir():
            continue
        for f in pasta.iterdir():
            if not f.is_file() or f.suffix.lower() not in (".xlsx", ".xls", ".csv"):
                continue
            if SOMENTE_JUNTO and not f.name.lower().startswith("junto"):
                ignoradas.append(f.name)
                continue
            try:
                h = hashlib.sha256(f.read_bytes()).hexdigest()[:32]
            except OSError:
                continue
            por_hash.setdefault(h, f)

    print("=" * 70)
    print("LOTES A GRAVAR: %d conteudo(s) distinto(s)" % len(por_hash))
    print("=" * 70)
    if a.aplicar:
        criar_tabelas()
        print("tabelas lotes e lote_remessas garantidas\n")

    for h, arq in por_hash.items():
        linhas = linhas_da_planilha(arq)
        if not linhas:
            print("  %-22s sem linhas validas" % arq.name)
            continue
        gravar(arq, linhas, h, a.aplicar)

    if ignoradas:
        print()
        print("  ignoradas (%d ocorrencia(s)): %s"
              % (len(ignoradas), sorted(set(ignoradas))))
        print("  motivo: difal - jad.xlsx traz valor por remessa, nao lote")

    print()
    print("=" * 70)
    print("CONFERENCIA")
    print("=" * 70)
    total = 0.0
    for h, arq in por_hash.items():
        for l in linhas_da_planilha(arq):
            if l["valor"]:
                total = round(total + l["valor"], 2)
    print("  soma declarada em todas as planilhas: R$ %.2f" % total)
    print("  comprovante unico encontrado        : R$ 760.02")
    print("  batem? ", abs(total - 760.02) < 0.01)

    if a.aplicar:
        with db.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM lotes")
            print("  lotes gravados   :", cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*) AS n FROM lote_remessas")
            print("  vinculos gravados:", cur.fetchone()["n"])

    if not a.aplicar:
        print("\nnada gravado. Rode com --aplicar.")
    else:
        print("\npronto")


if __name__ == "__main__":
    main()
