from pathlib import Path
import ast

ARQ = Path("pipeline.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "_dias_entre_datas" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

linhas = src.split("\n")
arvore = ast.parse(src)

no = next((n for n in arvore.body
           if isinstance(n, ast.FunctionDef) and n.name == "_montar_registro"), None)
if no is None:
    raise SystemExit("ABORTADO: _montar_registro nao esta no nivel do modulo.")

ini, fim = no.lineno - 1, no.end_lineno
trecho = linhas[ini:fim]

retornos = [i for i, l in enumerate(trecho) if l.strip() == "return registro"]
if not retornos:
    raise SystemExit("ABORTADO: 'return registro' nao encontrado.")
idx = retornos[-1]

trecho[idx:idx] = [
    "    # dias_reembolso: dias corridos entre o pagamento da Jadlog e o",
    "    # reembolso do cliente. O export calculava isso na hora e o banco",
    "    # ficava NULL, entao o dashboard (que le do banco) nunca encontrava",
    "    # registro com dias preenchidos e o tempo medio nunca era impresso.",
    '    registro["dias_reembolso"] = _dias_entre_datas(',
    '        registro.get("data_pagamento_jadlog"),',
    '        registro.get("data_reembolso_cliente"),',
    "    )",
    "",
]
linhas[ini:fim] = trecho

HELPER = '''def _dias_entre_datas(inicio, fim):
    """Dias corridos entre duas datas. None se faltar alguma.

    Aceita dd/mm/aaaa (formato da extracao) e aaaa-mm-dd (formato ISO que
    chega do banco em alguns caminhos). Data invalida devolve None: e
    melhor a planilha mostrar vazio do que um numero inventado.
    """
    from datetime import date

    def _converter(v):
        if not v:
            return None
        s = str(v).strip()[:10]
        try:
            if "/" in s:
                d, m, a = s.split("/")
                return date(int(a), int(m), int(d))
            a, m, d = s.split("-")
            return date(int(a), int(m), int(d))
        except (ValueError, TypeError):
            return None

    a, b = _converter(inicio), _converter(fim)
    if a is None or b is None:
        return None
    return (b - a).days

'''.rstrip("\n").split("\n") + ["", ""]

linhas[ini:ini] = HELPER

novo = "\n".join(linhas)
ast.parse(novo)

bak = Path("pipeline_antes_dias.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("helper na linha %d | bloco dentro de _montar_registro" % (ini + 1))
print("backup:", bak.name)
