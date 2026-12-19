"""Indice de comprovantes: indexa os PDFs e responde buscas.

Uso:
  python comprovantes.py indexar
  python comprovantes.py buscar --autenticacao "A.051.BB9.66B.69F.0EA"
  python comprovantes.py buscar --valor 28.47
  python comprovantes.py buscar --cnpj 17.475.239/0001-10
  python comprovantes.py buscar --remessa 18106900545290
  python comprovantes.py pendencias
  python comprovantes.py listar
"""
import argparse
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

DB = Path("data") / "reembolsos.db"
BASE = Path("data") / "Reembolsos"

SCHEMA = """
CREATE TABLE IF NOT EXISTS comprovantes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    numero_remessa  TEXT,
    tipo_documento  TEXT,
    caminho_arquivo TEXT UNIQUE,
    hash_arquivo    TEXT,
    valor           REAL,
    data_documento  TEXT,
    cnpj            TEXT,
    nome_pagador    TEXT,
    autenticacao    TEXT,
    referencia      TEXT,
    campos_json     TEXT,
    indexado_em     TEXT
);
CREATE INDEX IF NOT EXISTS idx_comp_autent  ON comprovantes(autenticacao);
CREATE INDEX IF NOT EXISTS idx_comp_valor   ON comprovantes(valor);
CREATE INDEX IF NOT EXISTS idx_comp_cnpj    ON comprovantes(cnpj);
CREATE INDEX IF NOT EXISTS idx_comp_remessa ON comprovantes(numero_remessa);
"""

EXTRATORES = {
    "GUIA_FISCAL": "_extrair_guia",
    "COMPROVANTE_JADLOG": "_extrair_comprovante_jadlog",
    "COMPROVANTE_REEMBOLSO": "_extrair_comprovante_cliente",
}

TIPOS = ("GUIA_FISCAL", "COMPROVANTE_JADLOG", "COMPROVANTE_REEMBOLSO")


def so_digitos(s):
    return re.sub(r"\D", "", s or "")


def chave_autent(s):
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()


def classificar(texto):
    up = (texto or "").upper()
    if "DOCUMENTO DE ARRECADA" in up and "RECEITAS ESTADUAIS" in up:
        return "GUIA_FISCAL"
    if "PR_IMPDA" in up:
        return "GUIA_FISCAL"
    if "PIX ENVIADO" in up or "CHAVE PIX" in up:
        return "COMPROVANTE_REEMBOLSO"
    if "NOSSO NUMERO" in up or "NR. AUTENTICACAO" in up or "PAGAMENTO DE TITULOS" in up:
        return "COMPROVANTE_JADLOG"
    return None


def extrair_campos(pr, pdf, texto, tipo):
    rotulo_log = {}
    fn = getattr(pr, EXTRATORES.get(tipo, ""), None)
    if callable(fn):
        campos = fn(texto, rotulo_log)
        campos["estados"] = pr._montar_estados(campos, rotulo_log)
        campos["_rotulos"] = rotulo_log
        return campos
    return pr.extrair_por_tipo(pdf, tipo)


def mapear(tipo, d):
    m = {"valor": None, "data_documento": None, "cnpj": None,
         "nome_pagador": None, "autenticacao": None, "referencia": None}
    if tipo == "COMPROVANTE_REEMBOLSO":
        m.update(valor=d.get("valor_reembolso"),
                 data_documento=d.get("data_reembolso"),
                 cnpj=d.get("cnpj_pagador"),
                 nome_pagador=d.get("nome_pagador"),
                 autenticacao=d.get("autenticacao"))
    elif tipo == "COMPROVANTE_JADLOG":
        m.update(valor=d.get("valor_pago_jadlog"),
                 data_documento=d.get("data_pagamento_jadlog"),
                 cnpj=d.get("cnpj_pagador"),
                 nome_pagador=d.get("nome_pagador"),
                 autenticacao=d.get("autenticacao"),
                 referencia=d.get("nosso_numero"))
    elif tipo == "GUIA_FISCAL":
        m.update(valor=d.get("valor_guia"),
                 data_documento=d.get("data_emissao") or d.get("data_vencimento"),
                 cnpj=d.get("cnpj"),
                 nome_pagador=d.get("cliente"),
                 referencia=d.get("numero_guia"))
    return m


def conectar():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def salvar(cur, remessa, tipo, pdf, h, m, payload):
    row = {
        "numero_remessa": remessa, "tipo_documento": tipo,
        "caminho_arquivo": str(pdf), "hash_arquivo": h,
        "valor": m["valor"], "data_documento": m["data_documento"],
        "cnpj": m["cnpj"], "nome_pagador": m["nome_pagador"],
        "autenticacao": m["autenticacao"], "referencia": m["referencia"],
        "campos_json": payload,
        "indexado_em": datetime.now().isoformat(timespec="seconds"),
    }
    existe = cur.execute(
        "SELECT id FROM comprovantes WHERE caminho_arquivo=?", (str(pdf),)
    ).fetchone()
    if existe:
        cur.execute("""UPDATE comprovantes SET numero_remessa=:numero_remessa,
            tipo_documento=:tipo_documento, hash_arquivo=:hash_arquivo, valor=:valor,
            data_documento=:data_documento, cnpj=:cnpj, nome_pagador=:nome_pagador,
            autenticacao=:autenticacao, referencia=:referencia, campos_json=:campos_json,
            indexado_em=:indexado_em WHERE caminho_arquivo=:caminho_arquivo""", row)
    else:
        cur.execute("""INSERT INTO comprovantes (numero_remessa, tipo_documento,
            caminho_arquivo, hash_arquivo, valor, data_documento, cnpj, nome_pagador,
            autenticacao, referencia, campos_json, indexado_em)
            VALUES (:numero_remessa, :tipo_documento, :caminho_arquivo, :hash_arquivo,
            :valor, :data_documento, :cnpj, :nome_pagador, :autenticacao,
            :referencia, :campos_json, :indexado_em)""", row)


def mostrar(rows, titulo):
    rows = list(rows)
    print("\n== %s (%d) ==" % (titulo, len(rows)))
    if not rows:
        print("  nada encontrado")
        return
    for r in rows:
        existe = "ARQUIVO OK" if Path(r["caminho_arquivo"]).is_file() else "ARQUIVO AUSENTE"
        valor = "-" if r["valor"] is None else ("%.2f" % r["valor"]).replace(".", ",")
        print("  %-21s R$ %-8s %-10s %-22s %s" % (
            r["tipo_documento"] or "-", valor, r["data_documento"] or "-",
            r["autenticacao"] or "-", existe))
        if r["referencia"]:
            print("      referencia %s" % r["referencia"])
        print("      remessa %s | %s" % (
            r["numero_remessa"], Path(r["caminho_arquivo"]).name))


def cmd_indexar(_args):
    import pdf_reader as pr
    from ocr_engine import extrair_texto

    if not BASE.is_dir():
        raise SystemExit("Pasta nao encontrada: %s" % BASE.resolve())

    con = conectar()
    cur = con.cursor()
    vistos = novos = atualizados = inalterados = ignorados = 0

    for pasta in sorted(p for p in BASE.iterdir() if p.is_dir()):
        remessa = pasta.name
        for pdf in sorted(pasta.glob("*.pdf")):
            vistos += 1
            h = hashlib.sha256(pdf.read_bytes()).hexdigest()
            row = cur.execute(
                "SELECT hash_arquivo FROM comprovantes WHERE caminho_arquivo=?", (str(pdf),)
            ).fetchone()
            if row and row["hash_arquivo"] == h:
                inalterados += 1
                continue
            texto = extrair_texto(pdf)
            if hasattr(pr, "_normalizar_texto"):
                texto = pr._normalizar_texto(texto)
            tipo = classificar(texto)
            if tipo is None:
                ignorados += 1
                print("  [?] tipo nao identificado: %s" % pdf.name)
                continue
            d = extrair_campos(pr, pdf, texto, tipo)
            m = mapear(tipo, d)
            payload = json.dumps({k: v for k, v in d.items() if k != "texto"},
                                 ensure_ascii=False, default=str)
            salvar(cur, remessa, tipo, pdf, h, m, payload)
            con.commit()
            if row:
                atualizados += 1
            else:
                novos += 1
            print("  [ok] %-22s %s" % (tipo, pdf.name))

    total = cur.execute("SELECT COUNT(*) FROM comprovantes").fetchone()[0]
    print("\nvistos %d | novos %d | atualizados %d | inalterados %d | ignorados %d"
          % (vistos, novos, atualizados, inalterados, ignorados))
    print("linhas na tabela: %d" % total)
    mostrar(cur.execute("SELECT * FROM comprovantes ORDER BY numero_remessa, tipo_documento"),
            "indice")
    con.close()


def cmd_buscar(args):
    if not any([args.autenticacao, args.valor is not None, args.cnpj,
                args.data, args.remessa, args.referencia]):
        print("informe --autenticacao, --valor, --data, --cnpj ou --remessa")
        return

    con = conectar()
    cur = con.cursor()

    if args.autenticacao:
        alvo = chave_autent(args.autenticacao)
        rows = [r for r in cur.execute("SELECT * FROM comprovantes")
                if chave_autent(r["autenticacao"]) == alvo]
        mostrar(rows, "autenticacao %s" % args.autenticacao)
        if rows:
            rem = rows[0]["numero_remessa"]
            mostrar(cur.execute(
                "SELECT * FROM comprovantes WHERE numero_remessa=? ORDER BY tipo_documento",
                (rem,)), "documentos da remessa %s" % rem)

    if args.valor is not None:
        rows = cur.execute(
            "SELECT * FROM comprovantes WHERE ABS(COALESCE(valor,-1) - ?) < 0.005",
            (args.valor,)).fetchall()
        if args.data:
            rows = [r for r in rows if (r["data_documento"] or "").startswith(args.data)]
        mostrar(rows, "valor %.2f%s" % (args.valor, " em " + args.data if args.data else ""))

    if args.cnpj:
        alvo = so_digitos(args.cnpj)
        rows = [r for r in cur.execute("SELECT * FROM comprovantes")
                if so_digitos(r["cnpj"]) == alvo]
        mostrar(rows, "cnpj %s" % args.cnpj)

    if args.referencia:
        alvo = so_digitos(args.referencia)
        rows = [r for r in cur.execute("SELECT * FROM comprovantes")
                if alvo and alvo in so_digitos(r["referencia"])]
        mostrar(rows, "referencia contem %s" % args.referencia)

    if args.remessa:
        mostrar(cur.execute(
            "SELECT * FROM comprovantes WHERE numero_remessa=? ORDER BY tipo_documento",
            (args.remessa,)), "remessa %s" % args.remessa)

    con.close()


NOVAS_COLUNAS = {
    "autenticacao_cliente": "TEXT",
    "id_transacao_cliente": "TEXT",
    "autenticacao_jadlog": "TEXT",
    "nosso_numero_jadlog": "TEXT",
}


def cmd_aplicar(_args):
    """Copia os identificadores do indice para a tabela reembolsos.

    O indice guarda o que o comprovante tem; a planilha exporta o que
    esta em reembolsos. Este comando faz a ponte entre as duas, casando
    por numero_remessa. Nao mexe em valor, data nem status.
    """
    con = conectar()
    cur = con.cursor()

    existentes = {r[1] for r in cur.execute('PRAGMA table_info("reembolsos")')}
    if not existentes:
        con.close()
        raise SystemExit("tabela reembolsos nao existe neste banco")

    criadas = []
    for nome, tipo in NOVAS_COLUNAS.items():
        if nome not in existentes:
            cur.execute('ALTER TABLE reembolsos ADD COLUMN "%s" %s' % (nome, tipo))
            criadas.append(nome)
    if criadas:
        con.commit()
        print("colunas criadas: %s" % ", ".join(criadas))

    remessas = [r[0] for r in cur.execute(
        "SELECT DISTINCT numero_remessa FROM comprovantes ORDER BY numero_remessa")]

    preenchidas = 0
    for rem in remessas:
        dados = {}
        for r in cur.execute(
                "SELECT tipo_documento, autenticacao, referencia FROM comprovantes "
                "WHERE numero_remessa=?", (rem,)):
            if r["tipo_documento"] == "COMPROVANTE_REEMBOLSO":
                dados["autenticacao_cliente"] = r["autenticacao"]
                dados["id_transacao_cliente"] = r["referencia"]
            elif r["tipo_documento"] == "COMPROVANTE_JADLOG":
                dados["autenticacao_jadlog"] = r["autenticacao"]
                dados["nosso_numero_jadlog"] = r["referencia"]
        dados = {k: v for k, v in dados.items() if v}
        if not dados:
            continue
        sets = ", ".join('"%s"=?' % k for k in dados)
        cur.execute("UPDATE reembolsos SET %s WHERE numero_remessa=?" % sets,
                    list(dados.values()) + [rem])
        if cur.rowcount:
            preenchidas += cur.rowcount
            print("  %s: %d linha(s)" % (rem, cur.rowcount))

    con.commit()
    total = cur.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]
    print("\nremessas no indice: %d | linhas de reembolsos atualizadas: %d"
          % (len(remessas), preenchidas))
    if total == 0:
        print("ATENCAO: reembolsos esta vazia.")
        print("  Essa tabela e alimentada pelo pipeline.py, nao pelo carga_v5.py.")
        print("  Rode o pipeline da remessa e repita: python comprovantes.py aplicar")
    con.close()


def cmd_pendencias(_args):
    con = conectar()
    cur = con.cursor()
    remessas = [r[0] for r in cur.execute(
        "SELECT DISTINCT numero_remessa FROM comprovantes ORDER BY numero_remessa")]
    faltando = []
    for rem in remessas:
        tipos = {r[0] for r in cur.execute(
            "SELECT tipo_documento FROM comprovantes WHERE numero_remessa=?", (rem,))}
        ausentes = [t for t in TIPOS if t not in tipos]
        if ausentes:
            faltando.append((rem, ausentes))
    print("\n== remessas com documento faltando (%d de %d) ==" % (len(faltando), len(remessas)))
    for rem, ausentes in faltando:
        print("  %-20s falta: %s" % (rem, ", ".join(ausentes)))
    if not faltando:
        print("  nenhuma: todas as remessas tem os 3 documentos")
    con.close()


def cmd_listar(_args):
    con = conectar()
    mostrar(con.execute(
        "SELECT * FROM comprovantes ORDER BY numero_remessa, tipo_documento"),
        "todos os comprovantes")
    con.close()


def main():
    ap = argparse.ArgumentParser(description="Indice de comprovantes")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("indexar", help="le os PDFs e grava no indice")

    b = sub.add_parser("buscar", help="busca comprovantes")
    b.add_argument("--autenticacao")
    b.add_argument("--valor", type=float)
    b.add_argument("--data")
    b.add_argument("--cnpj")
    b.add_argument("--referencia")
    b.add_argument("--remessa")

    sub.add_parser("aplicar", help="copia identificadores do indice para reembolsos")
    sub.add_parser("pendencias", help="remessas sem algum dos documentos")
    sub.add_parser("listar", help="todos os registros")

    args = ap.parse_args()
    if args.cmd == "indexar":
        cmd_indexar(args)
    elif args.cmd == "buscar":
        cmd_buscar(args)
    elif args.cmd == "aplicar":
        cmd_aplicar(args)
    elif args.cmd == "pendencias":
        cmd_pendencias(args)
    elif args.cmd == "listar":
        cmd_listar(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
