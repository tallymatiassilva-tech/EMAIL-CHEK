from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

if "rotulo:nosso_numero|barras_" in src:
    raise SystemExit("ABORTADO: correcao ja aplicada. Nada foi alterado.")

ini = next((i for i, l in enumerate(linhas)
            if l.startswith("def _buscar_nosso_numero(")), None)
if ini is None:
    raise SystemExit("ABORTADO: _buscar_nosso_numero nao encontrada.")

fim = len(linhas)
for j in range(ini + 1, len(linhas)):
    l = linhas[j]
    if l and not l[0].isspace() and (l.startswith("def ") or l.startswith("class ")):
        fim = j
        break

ultimo = max(i for i in range(ini, fim) if linhas[i].strip())

NOVA = r'''def _buscar_nosso_numero(texto: str, rotulo_log: dict) -> str | None:
    """Procura o "nosso numero" do comprovante.

    E o identificador que o banco imprime no comprovante e que costuma
    aparecer tambem no extrato — a autenticacao resolve o comprovante,
    mas nao aparece no extrato.

    Neste layout o OCR entrega tudo numa linha so:

        NOSSO NUMERO: 85610000000284701192026080500999000023496554

    Sao 44 digitos da linha digitavel de arrecadacao, sem os digitos
    verificadores que aparecem no codigo de barras. Por isso a primeira
    tentativa e uma sequencia longa (25 a 48 digitos): nesse tamanho nao
    ha como confundir com CNPJ, data ou valor monetario.

    Se nao houver sequencia longa, limpa CNPJ, data e valor do trecho e
    tenta uma sequencia curta, porque em outros layouts o rotulo vem
    sozinho e o valor na linha de baixo.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        if "nosso" not in _sem_acento(linha.lower()):
            continue

        for k in range(i, min(i + 3, len(linhas))):
            alvo = linhas[k]

            for m in re.finditer(r"\d{25,48}", alvo):
                rotulo_log["nosso_numero"] = "rotulo:nosso_numero|barras_%d" % (k - i)
                return m.group(0)

            trecho = alvo
            if RE_CNPJ:
                trecho = RE_CNPJ.sub(" ", trecho)
            trecho = re.sub(r"\d{2}[./]\d{2}[./]\d{2,4}", " ", trecho)
            trecho = re.sub(r"R\$\s*[\d.,]+", " ", trecho)

            m = re.search(r"\d{8,20}", trecho)
            if m:
                rotulo_log["nosso_numero"] = "rotulo:nosso_numero|curto_%d" % (k - i)
                return m.group(0)

    return None
'''

linhas[ini:ultimo + 1] = NOVA.rstrip("\n").split("\n")
novo = "\n".join(linhas)

ast.parse(novo)
print("sintaxe OK")

Path("pdf_reader_antes_nosso_v2.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("pdf_reader.py atualizado. Backup: pdf_reader_antes_nosso_v2.py.bak")
