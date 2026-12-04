from pathlib import Path
import ast
import re

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_uf_por_nome_estado" in src:
    raise SystemExit("ABORTADO: correcao do uf ja aplicada.")

linhas = src.split("\n")
arvore = ast.parse(src)

cands = []
for no in ast.walk(arvore):
    if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
        trecho = "\n".join(linhas[no.lineno - 1:no.end_lineno])
        if re.search(r"""campos\[\s*["']uf["']\s*\]""", trecho):
            cands.append((no, trecho))

if not cands:
    raise SystemExit(
        "ABORTADO: nenhuma funcao atribui campos['uf'].\n"
        "Rode e me mande:\n"
        '  Select-String -Path pdf_reader.py -Pattern "uf" -Context 2,2'
    )

if len(cands) > 1:
    guia = [(n, t) for n, t in cands if "guia" in n.name.lower()]
    if len(guia) != 1:
        raise SystemExit("ABORTADO: mais de uma funcao mexe em uf: %s"
                         % ", ".join(n.name for n, _ in cands))
    cands = guia

no, _ = cands[0]
params = {a.arg for a in no.args.args} | {a.arg for a in no.args.kwonlyargs}
falta = [p for p in ("texto", "rotulo_log") if p not in params]
if falta:
    raise SystemExit("ABORTADO: %s nao recebe %s. Me mande a assinatura dela."
                     % (no.name, falta))
print("funcao do uf:", no.name)

alvo = None
for i in range(no.lineno - 1, no.end_lineno):
    if re.search(r"""campos\[\s*["']uf["']\s*\]""", linhas[i]):
        alvo = i
if alvo is None:
    raise SystemExit("ABORTADO: nao localizei a linha de atribuicao do uf.")

TABELA = '''_UF_POR_ESTADO = {
    "ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM",
    "BAHIA": "BA", "CEARA": "CE", "DISTRITO FEDERAL": "DF",
    "ESPIRITO SANTO": "ES", "GOIAS": "GO", "MARANHAO": "MA",
    "MATO GROSSO DO SUL": "MS", "MATO GROSSO": "MT", "MINAS GERAIS": "MG",
    "PARAIBA": "PB", "PARANA": "PR", "PERNAMBUCO": "PE", "PIAUI": "PI",
    "PARA": "PA", "RIO GRANDE DO NORTE": "RN", "RIO GRANDE DO SUL": "RS",
    "RIO DE JANEIRO": "RJ", "RONDONIA": "RO", "RORAIMA": "RR",
    "SANTA CATARINA": "SC", "SAO PAULO": "SP", "SERGIPE": "SE",
    "TOCANTINS": "TO",
}


def _uf_por_nome_estado(texto: str, rotulo_log: dict) -> str | None:
    """Le a UF pelo nome do estado escrito no cabecalho.

    A guia DARE nao imprime campo "UF": ela poe o estado por extenso no
    alto do formulario ("GOVERNO DO ESTADO DE RORAIMA"). O rotulo UF:
    existe em layout de NF-e, nao neste — por isso o campo saia vazio.

    A busca so olha as primeiras linhas e exige uma palavra de cabecalho
    (GOVERNO, ESTADO, FAZENDA, SECRETARIA) na mesma linha do nome do
    estado. Um endereco de cliente no meio do documento nao vira UF.

    Nomes maiores sao testados antes, senao MATO GROSSO casaria dentro de
    MATO GROSSO DO SUL.
    """
    nomes = sorted(_UF_POR_ESTADO, key=len, reverse=True)

    for i, linha in enumerate(texto.splitlines()[:15]):
        b = _sem_acento(linha.upper())
        b = "".join(c if (c.isalpha() or c == " ") else " " for c in b)
        b = " ".join(b.split())
        if not any(p in b for p in ("GOVERNO", "ESTADO", "FAZENDA", "SECRETARIA")):
            continue

        for nome in nomes:
            if nome in b:
                uf = _UF_POR_ESTADO[nome]
                rotulo_log["uf"] = "cabecalho:estado_%s|linha_%d" % (uf, i)
                return uf

    return None
'''

bloco = TABELA.rstrip("\n").split("\n") + ["", ""]
linhas[no.lineno - 1:no.lineno - 1] = bloco
alvo += len(bloco)

indent = re.match(r"\s*", linhas[alvo]).group(0)
linhas.insert(alvo + 1, indent + 'if not campos.get("uf"):')
linhas.insert(alvo + 2, indent + '    campos["uf"] = _uf_por_nome_estado(texto, rotulo_log)')

novo = "\n".join(linhas)
ast.parse(novo)

bak = Path("pdf_reader_antes_uf.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("pdf_reader.py atualizado. Backup:", bak.name)
