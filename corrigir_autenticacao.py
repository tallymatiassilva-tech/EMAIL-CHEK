from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

ini = None
for i, l in enumerate(linhas):
    if l.startswith("def _buscar_autenticacao("):
        ini = i
        break
if ini is None:
    raise SystemExit("ABORTADO: funcao _buscar_autenticacao nao encontrada.")

fim = len(linhas)
for j in range(ini + 1, len(linhas)):
    l = linhas[j]
    if l and not l[0].isspace() and (l.startswith("def ") or l.startswith("class ")):
        fim = j
        break

ultimo = max(i for i in range(ini, fim) if linhas[i].strip())
sobra = [l for l in linhas[ultimo + 1:fim] if l.strip()]
if sobra:
    raise SystemExit("ABORTADO: conteudo inesperado depois da funcao: %r" % sobra[:3])

bloco = "\n".join(linhas[ini:ultimo + 1])
if "autentica" not in bloco or "re.search" not in bloco:
    raise SystemExit("ABORTADO: o bloco encontrado nao parece ser a funcao esperada.")

NOVA = r'''def _buscar_autenticacao(texto: str, rotulo_log: dict) -> str | None:
    """Procura o numero de autenticacao do comprovante.

    Antes a regex exigia o valor imediatamente depois do rotulo. No
    comprovante do Banco do Brasil vem um prefixo no meio —
    "Autenticacao SISBB: A.051.BB9.66B.69F.0EA" — e a busca falhava,
    deixando o campo NAO_LIDO mesmo com o dado impresso no documento.

    Agora cada ocorrencia do rotulo olha ate duas linhas seguintes,
    descarta um prefixo opcional (palavra curta seguida de ":" ou "=")
    e aceita o primeiro token com cara de autenticacao: 6+ caracteres
    de A-Z, 0-9, ponto e hifen, com pelo menos 3 digitos. Assim vale
    tanto "AUTENTICACAO: 728E9DA9E0BA5CB9" quanto
    "Autenticacao SISBB: A.051.BB9.66B.69F.0EA".
    """
    for m in re.finditer(r"autentica[cç][aã]o", texto, re.IGNORECASE):
        for linha in texto[m.end():].split("\n")[:2]:
            achado = re.search(
                r"(?:[A-Za-z]{2,12}\s*[:=]\s*)?([A-Z0-9][A-Z0-9.\-]{5,})",
                linha,
                re.IGNORECASE,
            )
            if not achado:
                continue
            valor = achado.group(1).strip(".-")
            if sum(c.isdigit() for c in valor) < 3:
                continue
            rotulo_log["autenticacao"] = "rotulo:autenticacao"
            return valor
    return None
'''

linhas[ini:ultimo + 1] = NOVA.rstrip("\n").split("\n")
novo = "\n".join(linhas)

ast.parse(novo)
print("sintaxe OK")

Path("pdf_reader_antes_autenticacao.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("pdf_reader.py atualizado. Backup: pdf_reader_antes_autenticacao.py.bak")
