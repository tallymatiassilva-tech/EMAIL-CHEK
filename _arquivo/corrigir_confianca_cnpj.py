from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

ALVO = """    if obrigatorios:
        ok = sum(1 for c in obrigatorios if estados.get(c) == CAMPO_OK)
        confianca = int(100 * ok / len(obrigatorios))
        completo = ok == len(obrigatorios)"""

NOVO = """    if obrigatorios:
        ok = 0
        for c in obrigatorios:
            estado = estados.get(c)
            if estado == CAMPO_OK:
                ok += 1
            elif c == "cnpj" and estado == CAMPO_BAIXA:
                # Na guia o CNPJ identifica o contribuinte, mas o DARE
                # nao traz rotulo legivel para ele: o valor so vem por
                # fallback. Valor presente ja satisfaz o criterio; a
                # conferencia contra o cliente acontece na conciliacao.
                # CNPJ ausente (NAO_LIDO) continua reprovando.
                ok += 1
        confianca = int(100 * ok / len(obrigatorios))
        completo = ok == len(obrigatorios)"""

n = src.count(ALVO)
if n != 1:
    raise SystemExit("ABORTADO: bloco de confianca encontrado %dx." % n)

novo = src.replace(ALVO, NOVO)
ast.parse(novo)
Path("pdf_reader_antes_confianca_cnpj.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("ok: cnpj em baixa_confianca passa a contar como preenchido")
