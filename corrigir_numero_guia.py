from pathlib import Path
import ast

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")
linhas = src.split("\n")

if "_dare_numero_guia" in src:
    raise SystemExit("ABORTADO: _dare_numero_guia ja existe. Nada foi alterado.")

ini = next((i for i, l in enumerate(linhas) if l.startswith("def _extrair_guia_dare(")), None)
if ini is None:
    raise SystemExit("ABORTADO: _extrair_guia_dare nao encontrada.")

fim = len(linhas)
for j in range(ini + 1, len(linhas)):
    l = linhas[j]
    if l and not l[0].isspace() and (l.startswith("def ") or l.startswith("class ")):
        fim = j
        break

ANTIGO = [
    '    campos["numero_guia"] = _buscar_numero_por_rotulo(',
    '        texto, ROTULOS_NUMERO_GUIA, rotulo_log, "numero_guia"',
    '    )',
]

achados = [
    i for i in range(ini, fim - 2)
    if [linhas[i], linhas[i + 1], linhas[i + 2]] == ANTIGO
]
if len(achados) != 1:
    raise SystemExit("ABORTADO: bloco numero_guia encontrado %dx na DARE." % len(achados))

pos = achados[0]
linhas[pos:pos + 3] = ['    campos["numero_guia"] = _dare_numero_guia(texto, rotulo_log)']

NOVA = r'''def _dare_numero_guia(texto: str, rotulo_log: dict) -> str | None:
    """Numero da guia no DARE, com corroboracao pelo codigo de barras.

    No DARE de Roraima o OCR le os rotulos em um bloco no topo e os
    valores em outro bloco embaixo. O rotulo "No DA GUIA" fica na linha
    23 e o valor na 39 — 16 linhas de distancia, muito alem do alcance
    de _buscar_numero_por_rotulo, e por isso o campo ficava NAO_LIDO.

    Para nao arriscar numero errado, exige corroboracao: o candidato
    precisa aparecer tambem na linha digitavel, onde o ultimo grupo e o
    numero da guia por convencao da arrecadacao estadual. Sem essa
    corroboracao devolve None e a remessa vai para conferencia.
    """
    linhas = texto.split("\n")

    finais = []
    todos = set()
    for linha in linhas:
        grupos = re.findall(r"\b\d{9,12}\b", re.sub(r"-\d\b", " ", linha))
        if len(grupos) >= 3:
            finais.append(grupos[-1])
            todos.update(grupos)

    if not todos:
        return None

    idx = None
    for i, linha in enumerate(linhas):
        baixa = _sem_acento(linha.lower())
        if re.search(r"n[ºo°]?\s*da\s*guia|numero\s*da\s*guia", baixa):
            idx = i
            break
    if idx is None:
        return None

    achados = []
    for j in range(idx, len(linhas)):
        alvo = linhas[j]
        if j > idx and _linha_proibida(alvo):
            continue
        for m in re.finditer(r"\b\d{9,12}\b", alvo):
            achados.append((m.group(0), j - idx))

    for cand, dist in achados:
        if cand in finais:
            rotulo_log["numero_guia"] = (
                "dare:ultimo_grupo_codigo_barras|linha_%d" % dist
            )
            return cand

    for cand, dist in achados:
        if cand in todos:
            rotulo_log["numero_guia"] = "dare:grupo_codigo_barras|linha_%d" % dist
            return cand

    return None


'''

linhas[ini:ini] = NOVA.split("\n")
novo = "\n".join(linhas)

ast.parse(novo)
print("sintaxe OK")

Path("pdf_reader_antes_numero_guia.py.bak").write_bytes(raw)
ARQ.write_bytes(novo.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("pdf_reader.py atualizado. Backup: pdf_reader_antes_numero_guia.py.bak")
