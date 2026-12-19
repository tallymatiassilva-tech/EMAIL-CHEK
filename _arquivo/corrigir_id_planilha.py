from pathlib import Path
import ast
import sys


def carregar(nome):
    p = Path(nome)
    raw = p.read_bytes()
    return p, raw, b"\r\n" in raw, raw.decode("utf-8").replace("\r\n", "\n")


def gravar(p, raw, crlf, novo, sufixo):
    ast.parse(novo)
    bak = p.parent / (p.stem + "_antes_" + sufixo + ".py.bak")
    bak.write_bytes(raw)
    p.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("  [ok] %s (backup %s)" % (p.name, bak.name))


# ---------- 1) pdf_reader.py ----------
print("1) pdf_reader.py")
p, raw, crlf, src = carregar("pdf_reader.py")
if "_buscar_id_transacao" in src:
    print("  [pulado] ja extrai")
else:
    linhas = src.split("\n")
    ini = next((i for i, l in enumerate(linhas)
                if l.startswith("def _extrair_comprovante_cliente(")), None)
    if ini is None:
        sys.exit("ABORTADO: _extrair_comprovante_cliente nao encontrada.")
    fim = len(linhas)
    for j in range(ini + 1, len(linhas)):
        l = linhas[j]
        if l and not l[0].isspace() and (l.startswith("def ") or l.startswith("class ")):
            fim = j
            break
    alvo = next((j for j in range(ini, fim)
                 if 'campos["autenticacao"]' in linhas[j]), None)
    if alvo is None:
        sys.exit('ABORTADO: nao achei campos["autenticacao"].')

    FUNC = r'''def _buscar_id_transacao(texto: str, rotulo_log: dict) -> str | None:
    """Le o ID da transacao do comprovante do cliente (BB PIX).

    Este campo e LEITURA E GRAVACAO, nunca validacao. Ele nao entra nos
    obrigatorios do tipo, nao altera a confianca do documento e nao
    rebaixa estado: o unico trabalho aqui e ler o que o banco imprimiu e
    devolver para ser gravado e exportado.

    A regra comeca com "lido:", nao com "fallback:". Isso importa porque
    _estado_do_campo so rebaixa o que comeca com "fallback:" — um campo
    de busca nao deve carregar julgamento de qualidade.

    "ocr_ambiguo" aparece quando o valor tem letras fora de A-F, o que
    costuma indicar troca de 0 por O pelo OCR. E registro de auditoria,
    nao aprovacao: o valor e gravado como veio, sem trocar digito no
    chute. Uma chave inventada que parece certa e pior que uma chave que
    se sabe conferir.
    """
    for i, linha in enumerate(texto.split("\n")):
        corte = re.split(r"[:;]", linha, 1)
        if len(corte) != 2:
            continue
        prefixo = re.sub(r"[^a-z]", "", corte[0].lower())
        if prefixo not in ("id", "ld"):
            continue

        bruto = re.sub(r"[^A-Za-z0-9]", "", corte[1]).upper()
        if len(bruto) < 20:
            continue

        regra = "lido:id_transacao|linha_%d" % i
        if re.search(r"[G-Z]", bruto):
            regra += "|ocr_ambiguo"
        rotulo_log["id_transacao"] = regra
        return bruto

    return None
'''
    bloco = FUNC.rstrip("\n").split("\n") + ["", ""]
    linhas[ini:ini] = bloco
    linhas.insert(alvo + len(bloco) + 1,
                  '    campos["id_transacao"] = _buscar_id_transacao(texto, rotulo_log)')
    gravar(p, raw, crlf, "\n".join(linhas), "id")

# ---------- 2) database.py ----------
print("2) database.py")
p, raw, crlf, src = carregar("database.py")
if "id_transacao_cliente" in src:
    print("  [pulado] migracao ja existe")
else:
    tree = ast.parse(src)
    dic = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "MIGRACOES" for t in node.targets):
            dic = node.value
    if dic is None:
        sys.exit("ABORTADO: MIGRACOES nao encontrada.")
    versoes = [k.value for k in dic.keys
               if isinstance(k, ast.Constant) and isinstance(k.value, int)]
    proxima = (max(versoes) + 1) if versoes else 1
    linhas = src.split("\n")
    entrada = [
        "    %d: {" % proxima,
        '        "descricao": "identificadores de comprovante (busca, nao validacao)",',
        '        "colunas": {',
        '            "autenticacao_cliente": "TEXT",',
        '            "id_transacao_cliente": "TEXT",',
        '            "autenticacao_jadlog": "TEXT",',
        '            "nosso_numero_jadlog": "TEXT",',
        "        },",
        "    },",
    ]
    linhas[dic.end_lineno - 1:dic.end_lineno - 1] = entrada
    print("  versao nova: v%d" % proxima)
    gravar(p, raw, crlf, "\n".join(linhas), "migracao")

# ---------- 3) export_excel.py ----------
print("3) export_excel.py")
p, raw, crlf, src = carregar("export_excel.py")
if "id_transacao_cliente" in src:
    print("  [pulado] colunas ja existem")
else:
    linhas = src.split("\n")
    ini = next((i for i, l in enumerate(linhas) if l.startswith("COLUNAS = [")), None)
    if ini is None:
        sys.exit("ABORTADO: COLUNAS = [ nao encontrada.")
    fim = next((j for j in range(ini + 1, len(linhas)) if linhas[j].rstrip() == "]"), None)
    if fim is None:
        sys.exit("ABORTADO: fim de COLUNAS nao encontrado.")
    linhas[fim:fim] = [
        '    ("autenticacao_cliente", "Autenticação Cliente", 26),',
        '    ("id_transacao_cliente", "ID Transação Cliente", 32),',
        '    ("autenticacao_jadlog", "Autenticação Jadlog", 22),',
        '    ("nosso_numero_jadlog", "Nosso Número Jadlog", 34),',
    ]
    gravar(p, raw, crlf, "\n".join(linhas), "ids")

# ---------- 4) comprovantes.py ----------
print("4) comprovantes.py")
p, raw, crlf, src = carregar("comprovantes.py")
novo = src
if "cmd_aplicar" in novo:
    print("  [pulado] ja tem cmd_aplicar")
else:
    A1 = ('                 autenticacao=d.get("autenticacao"))\n'
          '    elif tipo == "COMPROVANTE_JADLOG":')
    N1 = ('                 autenticacao=d.get("autenticacao"),\n'
          '                 referencia=d.get("id_transacao"))\n'
          '    elif tipo == "COMPROVANTE_JADLOG":')
    if novo.count(A1) != 1:
        sys.exit("ABORTADO: mapeamento do cliente nao encontrado.")
    novo = novo.replace(A1, N1)

    A2 = "def cmd_pendencias(_args):"
    N2 = '''CAMPOS_REEMBOLSOS = (
    "autenticacao_cliente",
    "id_transacao_cliente",
    "autenticacao_jadlog",
    "nosso_numero_jadlog",
)


def cmd_aplicar(_args):
    """Copia os identificadores lidos para a tabela reembolsos.

    reembolsos e o que o export_excel le; o indice e o que os PDFs tem.
    A ponte e o numero_remessa. Nao mexe em valor, data nem status.

    As colunas vem da migracao do database.py. Se faltarem, a migracao
    ainda nao rodou — criar por fora faria o schema divergir da versao
    registrada em schema_version.
    """
    con = conectar()
    cur = con.cursor()

    existentes = {r[1] for r in cur.execute('PRAGMA table_info("reembolsos")')}
    if not existentes:
        con.close()
        raise SystemExit("tabela reembolsos nao existe neste banco")

    faltando = [c for c in CAMPOS_REEMBOLSOS if c not in existentes]
    if faltando:
        con.close()
        raise SystemExit(
            "faltam colunas: %s\\nrode antes: python -c \\"import database; database.get_conn()\\""
            % ", ".join(faltando))

    remessas = [r[0] for r in cur.execute(
        "SELECT DISTINCT numero_remessa FROM comprovantes ORDER BY numero_remessa")]

    atualizadas = 0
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
            atualizadas += cur.rowcount
            print("  %s: %d linha(s)" % (rem, cur.rowcount))

    con.commit()
    total = cur.execute("SELECT COUNT(*) FROM reembolsos").fetchone()[0]
    print("\\nremessas no indice: %d | linhas atualizadas: %d"
          % (len(remessas), atualizadas))
    if total == 0:
        print("ATENCAO: reembolsos esta vazia (0 linhas).")
        print("  Quem popula essa tabela e o pipeline.py, nao o carga_v5.py.")
    con.close()


def cmd_planilha(_args):
    """Gera comprovantes.csv com os identificadores, para abrir no Excel.

    Ponto e virgula e BOM utf-8: abre com acento correto no Excel em
    portugues, sem importacao.
    """
    import csv

    con = conectar()
    cols = ("numero_remessa", "tipo_documento", "valor", "data_documento",
            "cnpj", "nome_pagador", "autenticacao", "referencia")
    rows = list(con.execute(
        "SELECT * FROM comprovantes ORDER BY numero_remessa, tipo_documento"))
    con.close()

    destino = Path("comprovantes.csv")
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(cols)
        for r in rows:
            w.writerow(["" if r[c] is None else r[c] for c in cols])
    print("gravado: %s (%d linha(s))" % (destino.resolve(), len(rows)))


def cmd_pendencias(_args):'''
    if novo.count(A2) != 1:
        sys.exit("ABORTADO: cmd_pendencias nao encontrado.")
    novo = novo.replace(A2, N2)

    A3 = '    sub.add_parser("pendencias", help="remessas sem algum dos documentos")'
    N3 = ('    sub.add_parser("aplicar", help="copia identificadores para reembolsos")\n'
          '    sub.add_parser("planilha", help="gera CSV do indice")\n' + A3)
    if novo.count(A3) != 1:
        sys.exit("ABORTADO: subparser pendencias nao encontrado.")
    novo = novo.replace(A3, N3)

    A4 = ('    elif args.cmd == "pendencias":\n'
          '        cmd_pendencias(args)')
    N4 = ('    elif args.cmd == "aplicar":\n'
          '        cmd_aplicar(args)\n'
          '    elif args.cmd == "planilha":\n'
          '        cmd_planilha(args)\n'
          '    elif args.cmd == "pendencias":\n'
          '        cmd_pendencias(args)')
    if novo.count(A4) != 1:
        sys.exit("ABORTADO: dispatch nao encontrado.")
    novo = novo.replace(A4, N4)
    gravar(p, raw, crlf, novo, "ids")

print()
print("sintaxe OK nos quatro arquivos")
