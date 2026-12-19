from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

if "corroborado:cnpj_repetido" in src:
    raise SystemExit("ABORTADO: patch ja aplicado. Nada foi alterado.")

ini = next((i for i, l in enumerate(linhas) if l.startswith("def _primeiro_cnpj(")), None)
if ini is None:
    raise SystemExit("ABORTADO: _primeiro_cnpj nao encontrada.")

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
if "fallback:primeiro_cnpj" not in bloco or "RE_CNPJ.finditer" not in bloco:
    raise SystemExit("ABORTADO: o bloco encontrado nao parece ser a funcao esperada.")

NOVA = r'''def _primeiro_cnpj(texto: str, rotulo_log: dict, campo: str) -> str | None:
    """Ultimo recurso: primeiro CNPJ valido do texto.

    Um CNPJ achado por posicao nao tem rotulo que o confirme, entao o
    estado sai BAIXA. Mas quando o mesmo CNPJ aparece duas ou mais vezes
    no documento, ele e o CNPJ do proprio documento — nenhum numero
    solto se repete por acaso. Nesse caso a regra registrada vira
    "corroborado:cnpj_repetido", que nao comeca com "fallback:", e o
    estado sobe para OK.

    Isso importa porque a confianca do documento e calculada sobre os
    campos obrigatorios: na guia DARE o cnpj e obrigatorio, e um
    fallback nao corroborado derrubava a guia inteira para 66%.

    O valor devolvido e o mesmo de antes. Muda apenas a prova registrada.
    """
    achados = []
    for m in RE_CNPJ.finditer(texto):
        c = _cnpj_valido(m.group(1))
        if c:
            achados.append(c)

    if not achados:
        return None

    primeiro = achados[0]
    repeticoes = achados.count(primeiro)
    if repeticoes >= 2:
        rotulo_log[campo] = "corroborado:cnpj_repetido_x%d" % repeticoes
    else:
        rotulo_log[campo] = "fallback:primeiro_cnpj"
    return primeiro
'''

linhas[ini:ultimo + 1] = NOVA.rstrip("\n").split("\n")
novo = "\n".join(linhas)

ast.parse(novo)
print("sintaxe OK")

Path("pdf_reader_antes_cnpj_corroborado.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("pdf_reader.py atualizado. Backup: pdf_reader_antes_cnpj_corroborado.py.bak")
