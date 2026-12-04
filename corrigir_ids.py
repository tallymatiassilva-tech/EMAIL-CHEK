from pathlib import Path
import ast

ARQ = Path("comprovantes.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "id_transacao_cliente" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

ALTERACOES = []

A1 = """                 autenticacao=d.get("autenticacao"))
    elif tipo == "COMPROVANTE_JADLOG":"""
N1 = """                 autenticacao=d.get("autenticacao"),
                 referencia=d.get("id_transacao"))
    elif tipo == "COMPROVANTE_JADLOG":"""
ALTERACOES.append(("mapeamento", A1, N1))

A2 = "def cmd_pendencias(_args):"
N2 = '''NOVAS_COLUNAS = {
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
    print("\\nremessas no indice: %d | linhas de reembolsos atualizadas: %d"
          % (len(remessas), preenchidas))
    if total == 0:
        print("ATENCAO: reembolsos esta vazia.")
        print("  Essa tabela e alimentada pelo pipeline.py, nao pelo carga_v5.py.")
        print("  Rode o pipeline da remessa e repita: python comprovantes.py aplicar")
    con.close()


def cmd_pendencias(_args):'''
ALTERACOES.append(("comando", A2, N2))

A3 = '    sub.add_parser("pendencias", help="remessas sem algum dos documentos")'
N3 = '    sub.add_parser("aplicar", help="copia identificadores do indice para reembolsos")\n' + A3
ALTERACOES.append(("subparser", A3, N3))

A4 = """    elif args.cmd == "pendencias":
        cmd_pendencias(args)"""
N4 = """    elif args.cmd == "aplicar":
        cmd_aplicar(args)
    elif args.cmd == "pendencias":
        cmd_pendencias(args)"""
ALTERACOES.append(("dispatch", A4, N4))

novo = src
for nome, antigo, substituto in ALTERACOES:
    n = novo.count(antigo)
    if n != 1:
        raise SystemExit("ABORTADO em '%s': trecho encontrado %dx." % (nome, n))
    novo = novo.replace(antigo, substituto)

ast.parse(novo)
print("sintaxe OK | 4 alteracoes aplicadas")

Path("comprovantes_antes_ids.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("comprovantes.py atualizado. Backup: comprovantes_antes_ids.py.bak")
