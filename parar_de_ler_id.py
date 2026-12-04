from pathlib import Path
import ast


def ler(nome):
    p = Path(nome)
    raw = p.read_bytes()
    return p, raw, b"\r\n" in raw, raw.decode("utf-8").replace("\r\n", "\n")


def gravar(p, raw, crlf, novo, tag):
    ast.parse(novo)
    bak = p.parent / (p.stem + "_antes_" + tag + ".py.bak")
    bak.write_bytes(raw)
    p.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("  [ok] %s" % p.name)


print("1) comprovantes.py")
p, raw, crlf, src = ler("comprovantes.py")
A = ('                 autenticacao=d.get("autenticacao"),\n'
     '                 referencia=d.get("id_transacao"))\n'
     '    elif tipo == "COMPROVANTE_JADLOG":')
if A not in src:
    print("  [nada a fazer]")
else:
    if src.count(A) != 1:
        raise SystemExit("ABORTADO: bloco do cliente ambiguo.")
    N = ('                 autenticacao=d.get("autenticacao"))\n'
         '    elif tipo == "COMPROVANTE_JADLOG":')
    gravar(p, raw, crlf, src.replace(A, N), "sem_id")

print("2) pdf_reader.py")
p, raw, crlf, src = ler("pdf_reader.py")
if "_buscar_id_transacao" not in src:
    print("  [nada a fazer]")
else:
    linhas = src.split("\n")
    ini = next(i for i, l in enumerate(linhas)
               if l.startswith("def _buscar_id_transacao("))
    fim = len(linhas)
    for j in range(ini + 1, len(linhas)):
        l = linhas[j]
        if l and not l[0].isspace() and (l.startswith("def ") or l.startswith("class ")):
            fim = j
            break
    del linhas[ini:fim]
    novo = "\n".join(l for l in linhas if "_buscar_id_transacao" not in l)
    if "id_transacao" in novo:
        raise SystemExit("ABORTADO: sobrou id_transacao em pdf_reader.py")
    gravar(p, raw, crlf, novo, "sem_id")

print()
print("sintaxe OK")
