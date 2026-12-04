from pathlib import Path
import ast

ARQ = Path("export_excel.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

if "nosso_numero_jadlog" in src:
    raise SystemExit("ABORTADO: colunas ja adicionadas.")

ini = next((i for i, l in enumerate(linhas) if l.startswith("COLUNAS = [")), None)
if ini is None:
    raise SystemExit("ABORTADO: COLUNAS = [ nao encontrada.")

fim = None
for j in range(ini + 1, len(linhas)):
    if linhas[j].strip() == "]":
        fim = j
        break
if fim is None:
    raise SystemExit("ABORTADO: fim da lista COLUNAS nao encontrado.")

NOVAS = [
    '    ("autenticacao_cliente", "Autenticação Cliente", 26),',
    '    ("id_transacao_cliente", "ID Transação Cliente", 32),',
    '    ("autenticacao_jadlog", "Autenticação Jadlog", 22),',
    '    ("nosso_numero_jadlog", "Nosso Número Jadlog", 34),',
]
linhas[fim:fim] = NOVAS

novo = "\n".join(linhas)
ast.parse(novo)
print("sintaxe OK")

Path("export_excel_antes_ids.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("export_excel.py atualizado. Backup: export_excel_antes_ids.py.bak")
print("conferir: python -c \"import export_excel as ex; print(len(ex.COLUNAS))\"")
