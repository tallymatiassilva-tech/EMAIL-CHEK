from pathlib import Path
import ast

ARQ = Path("comprovantes.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "--referencia" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

ALTERACOES = []

A1 = """                 autenticacao=d.get("autenticacao"))
    elif tipo == "GUIA_FISCAL":"""
N1 = """                 autenticacao=d.get("autenticacao"),
                 referencia=d.get("nosso_numero"))
    elif tipo == "GUIA_FISCAL":"""
ALTERACOES.append(("mapeamento", A1, N1))

A2 = """        print("      remessa %s | %s" % (
            r["numero_remessa"], Path(r["caminho_arquivo"]).name))"""
N2 = """        if r["referencia"]:
            print("      referencia %s" % r["referencia"])
        print("      remessa %s | %s" % (
            r["numero_remessa"], Path(r["caminho_arquivo"]).name))"""
ALTERACOES.append(("listagem", A2, N2))

A3 = """    b.add_argument("--cnpj")
    b.add_argument("--remessa")"""
N3 = """    b.add_argument("--cnpj")
    b.add_argument("--referencia")
    b.add_argument("--remessa")"""
ALTERACOES.append(("argumento", A3, N3))

A4 = """    if not any([args.autenticacao, args.valor is not None, args.cnpj,
                args.data, args.remessa]):"""
N4 = """    if not any([args.autenticacao, args.valor is not None, args.cnpj,
                args.data, args.remessa, args.referencia]):"""
ALTERACOES.append(("validacao", A4, N4))

A5 = """    if args.remessa:
        mostrar(cur.execute("""
N5 = """    if args.referencia:
        alvo = so_digitos(args.referencia)
        rows = [r for r in cur.execute("SELECT * FROM comprovantes")
                if alvo and alvo in so_digitos(r["referencia"])]
        mostrar(rows, "referencia contem %s" % args.referencia)

    if args.remessa:
        mostrar(cur.execute("""
ALTERACOES.append(("busca", A5, N5))

novo = src
for nome, antigo, substituto in ALTERACOES:
    n = novo.count(antigo)
    if n != 1:
        raise SystemExit("ABORTADO em '%s': trecho encontrado %dx." % (nome, n))
    novo = novo.replace(antigo, substituto)

ast.parse(novo)
print("sintaxe OK | 5 alteracoes aplicadas")

Path("comprovantes_antes_referencia.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("comprovantes.py atualizado. Backup: comprovantes_antes_referencia.py.bak")
