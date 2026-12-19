from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "uf_por_nome_estado" in src:
    raise SystemExit("ABORTADO: correcao do uf ja aplicada.")

linhas = src.split("\n")
arvore = ast.parse(src)

alvo = next((n for n in arvore.body
             if isinstance(n, ast.FunctionDef) and n.name == "extrair_por_tipo"), None)
if alvo is None:
    raise SystemExit("ABORTADO: extrair_por_tipo nao esta no nivel do modulo.")

ini, fim = alvo.lineno - 1, alvo.end_lineno
trecho = linhas[ini:fim]

i_import = next((k for k, l in enumerate(trecho)
                 if l.strip() == "from ocr_engine import extrair_texto"), None)
i_montar = next((k for k, l in enumerate(trecho)
                 if l.strip() == "estados = _montar_estados(campos, rotulo_log)"), None)

if i_import is None:
    raise SystemExit("ABORTADO: import local do ocr_engine nao encontrado.")
if i_montar is None:
    raise SystemExit("ABORTADO: chamada de _montar_estados nao encontrada.")

trecho.insert(i_import + 1, "    from uf_dare import uf_por_nome_estado")
i_montar += 1

trecho[i_montar:i_montar] = [
    '    # A guia DARE nao imprime "UF:": poe o estado por extenso no',
    "    # cabecalho (GOVERNO DO ESTADO DE RORAIMA). Preenche aqui, antes de",
    "    # _montar_estados, para o campo receber regra e estado como os demais.",
    '    if tipo == TipoDoc.GUIA and not campos.get("uf"):',
    '        campos["uf"] = uf_por_nome_estado(texto, rotulo_log)',
    "",
]

linhas[ini:fim] = trecho
novo = "\n".join(linhas)
ast.parse(novo)

bak = Path("pdf_reader_antes_uf.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("inserido em extrair_por_tipo: import na linha %d, bloco na linha %d"
      % (ini + i_import + 2, ini + i_montar + 1))
print("backup:", bak.name)
