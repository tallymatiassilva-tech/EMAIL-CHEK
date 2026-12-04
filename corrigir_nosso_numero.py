from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
PDF = Path(r"data\Reembolsos\18106900545290\GILSON J C AZEVEDO2.pdf")

# --- 0) mostrar o que o OCR leu antes de mexer em nada ---
try:
    import pdf_reader as pr
    from ocr_engine import extrair_texto
    texto = pr._normalizar_texto(extrair_texto(PDF))
    print("LINHAS COM 'nosso' NO COMPROVANTE JADLOG:")
    achou = False
    for i, l in enumerate(texto.splitlines()):
        if "nosso" in pr._sem_acento(l.lower()):
            print("  %3d | %s" % (i, l))
            achou = True
    if not achou:
        print("  nenhuma linha com 'nosso' — o rotulo pode estar diferente")
    print()
except Exception as e:
    print("aviso: nao consegui ler o PDF antes do patch:", e)

# --- 1) aplicar ---
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

if "_buscar_nosso_numero" in src:
    raise SystemExit("ABORTADO: _buscar_nosso_numero ja existe. Nada foi alterado.")

ini = next((i for i, l in enumerate(linhas)
            if l.startswith("def _extrair_comprovante_jadlog(")), None)
if ini is None:
    raise SystemExit("ABORTADO: _extrair_comprovante_jadlog nao encontrada.")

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
if alvo is None:
    for j in range(ini, fim):
        if linhas[j].strip() == "return campos":
            alvo = j - 1
if alvo is None:
    raise SystemExit("ABORTADO: nao achei onde inserir a chamada na funcao.")

FUNC = r'''def _buscar_nosso_numero(texto: str, rotulo_log: dict) -> str | None:
    """Procura o "nosso numero" do boleto no comprovante.

    E o identificador que o banco imprime no comprovante e que costuma
    aparecer tambem no extrato, por isso serve como chave de busca — a
    autenticacao resolve o comprovante, mas nao aparece no extrato.

    Aceita rotulo com acento, ordinal e abreviacoes ("Nosso Numero",
    "Nosso No", "Nosso Nro"). O valor pode vir depois de dois pontos na
    mesma linha ou ate duas linhas abaixo, porque em alguns layouts a
    coluna escorrega.

    Antes de procurar o numero, remove CNPJ, data e valor em reais do
    trecho: esses aparecem perto do rotulo e seriam capturados como
    nosso numero.
    """
    linhas = texto.split("\n")

    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        if "nosso" not in baixa:
            continue

        for k in range(i, min(i + 3, len(linhas))):
            trecho = linhas[k]
            if RE_CNPJ:
                trecho = RE_CNPJ.sub(" ", trecho)
            trecho = re.sub(r"\d{2}[./]\d{2}[./]\d{2,4}", " ", trecho)
            trecho = re.sub(r"R\$\s*[\d.,]+", " ", trecho)

            m = re.search(r"(\d[\d.\- ]{6,}\d)", trecho)
            if not m:
                continue
            digitos = re.sub(r"\D", "", m.group(1))
            if not (8 <= len(digitos) <= 20):
                continue
            rotulo_log["nosso_numero"] = "rotulo:nosso_numero|linha_%d" % (k - i)
            return digitos

    return None
'''

bloco = FUNC.rstrip("\n").split("\n") + ["", ""]
linhas[ini:ini] = bloco
delta = len(bloco)
linhas.insert(alvo + delta + 1,
              '    campos["nosso_numero"] = _buscar_nosso_numero(texto, rotulo_log)')

novo = "\n".join(linhas)
ast.parse(novo)
print("sintaxe OK")

Path("pdf_reader_antes_nosso_numero.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("pdf_reader.py atualizado. Backup: pdf_reader_antes_nosso_numero.py.bak")
print("proximo passo: python teste_nosso_numero.py")
