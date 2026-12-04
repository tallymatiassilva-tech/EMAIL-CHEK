from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

if "_buscar_id_transacao" in src:
    raise SystemExit("ABORTADO: _buscar_id_transacao ja existe.")

ini = next((i for i, l in enumerate(linhas)
            if l.startswith("def _extrair_comprovante_cliente(")), None)
if ini is None:
    raise SystemExit("ABORTADO: _extrair_comprovante_cliente nao encontrada.")

fim = len(linhas)
for j in range(ini + 1, len(linhas)):
    l = linhas[j]
    if l and not l[0].isspace() and (l.startswith("def ") or l.startswith("class ")):
        fim = j
        break

alvo = None
for j in range(ini, fim):
    if 'campos["autenticacao"]' in linhas[j]:
        alvo = j
        break
if alvo is None:
    for j in range(ini, fim):
        if linhas[j].strip() == "return campos":
            alvo = j - 1
            break
if alvo is None:
    raise SystemExit("ABORTADO: nao achei onde inserir a chamada.")

FUNC = r'''def _buscar_id_transacao(texto: str, rotulo_log: dict) -> str | None:
    """Extrai o ID da transacao do comprovante do cliente (BB PIX).

    O comprovante do BB imprime uma linha "ID:" com um identificador
    longo — e o numero que o banco mostra na consulta da transacao, por
    isso serve para achar o comprovante a partir do extrato.

    Neste layout o OCR erra essa linha com frequencia, trocando 0 por O e
    1 por I. A regra entao e: so sobe como limpo quando tem apenas
    digitos e letras A-F (faixa hexadecimal). Qualquer letra fora dessa
    faixa marca o campo como BAIXA, mas o valor e gravado mesmo assim,
    para conferencia manual.

    Corrigir no chute (O->0, I->1) produziria um numero que parece
    confiavel e nao e — pior que um numero ausente.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        prefixo = re.sub(r"[^a-z]", "", baixa)
        if not prefixo.startswith("id"):
            continue

        m = re.search(r"[:;]\s*(.{18,})", linha)
        if not m:
            continue

        bruto = re.sub(r"[^A-Za-z0-9]", "", m.group(1)).upper()
        if len(bruto) < 18:
            continue

        if re.search(r"[G-Z]", bruto):
            rotulo_log["id_transacao"] = "fallback:id_transacao|ocr_ambiguo"
        else:
            rotulo_log["id_transacao"] = "rotulo:id_transacao|linha_%d" % i
        return bruto

    return None
'''

bloco = FUNC.rstrip("\n").split("\n") + ["", ""]
linhas[ini:ini] = bloco
delta = len(bloco)
linhas.insert(alvo + delta + 1,
              '    campos["id_transacao"] = _buscar_id_transacao(texto, rotulo_log)')

novo = "\n".join(linhas)
ast.parse(novo)
print("sintaxe OK")

Path("pdf_reader_antes_id_transacao.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("pdf_reader.py atualizado. Backup: pdf_reader_antes_id_transacao.py.bak")
