from pathlib import Path
import ast

ARQ = Path("pipeline.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "MAPA_NOMES_COLUNA" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")

arvore = ast.parse(src)
no = next((n for n in arvore.body
           if isinstance(n, ast.FunctionDef) and n.name == "aplicar_correcoes"), None)
if no is None:
    raise SystemExit("ABORTADO: aplicar_correcoes nao esta no nivel do modulo.")

linhas = src.split("\n")
ini = no.lineno - 1
if no.decorator_list:
    ini = min(d.lineno for d in no.decorator_list) - 1
fim = no.end_lineno

NOVO = '''MAPA_NOMES_COLUNA = {
    # A tela usa o nome do campo na extracao; a tabela usa outro nome.
    # Sem este mapa, o UPDATE era montado com "SET cnpj=?" e o SQLite
    # falhava com "no such column", derrubando a gravacao inteira —
    # inclusive os campos que estavam corretos na mesma correcao.
    "cnpj": "cnpj_guia",
    "valor_reembolso": "valor_reembolso_cliente",
    "data_reembolso": "data_reembolso_cliente",
}

_COLUNAS_TABELA = None


def _colunas_reembolsos() -> set:
    """Nomes das colunas reais da tabela reembolsos, lidos uma vez."""
    global _COLUNAS_TABELA
    if _COLUNAS_TABELA is None:
        with db.cursor() as cur:
            cur.execute("PRAGMA table_info(reembolsos)")
            _COLUNAS_TABELA = {r[1] for r in cur.fetchall()}
    return _COLUNAS_TABELA


def aplicar_correcoes(remessa: str, correcoes: dict) -> dict:
    """Aplica as correções feitas na tela de conferência.

    Valida cada campo contra as colunas reais da tabela, em vez de confiar
    apenas em NOMES_CAMPOS (que é a lista de exibição da tela e contém
    nomes que não existem como coluna).
    """
    atual = db.buscar_por_remessa(remessa)
    if not atual:
        return {"ok": False, "motivo": "Remessa não encontrada"}

    campos_validos = set(NOMES_CAMPOS.keys())
    colunas = _colunas_reembolsos()
    aplicadas = {}   # nome de coluna -> valor (vai para o UPDATE)
    corrigidos = {}  # nome da extracao -> valor (estados e reavaliacao)
    for campo, valor in correcoes.items():
        if campo not in campos_validos:
            log.warning("Campo desconhecido ignorado: %s", campo)
            continue
        coluna = MAPA_NOMES_COLUNA.get(campo, campo)
        if coluna not in colunas:
            log.warning("Campo %s sem coluna na tabela (%s) — ignorado", campo, coluna)
            continue
        aplicadas[coluna] = valor
        corrigidos[campo] = valor

    if not corrigidos:
        return {"ok": False, "motivo": "Nenhum campo válido para corrigir"}

    # Atualiza os estados: campo corrigido à mão passa a OK
    estados = {}
    if atual.get("campos_estado"):
        try:
            estados = json.loads(atual["campos_estado"])
        except json.JSONDecodeError:
            estados = {}

    for campo in corrigidos:
        for arquivo, mapa in estados.items():
            if isinstance(mapa, dict) and campo in mapa:
                mapa[campo] = CAMPO_OK

    aplicadas["campos_estado"] = json.dumps(estados, ensure_ascii=False)

    # Reavalia a completude com os valores corrigidos
    faltando = _reavaliar_faltando(atual, corrigidos)
    if not faltando:
        aplicadas["status"] = Status.AGUARDANDO
        aplicadas["motivo_incompleta"] = None
    else:
        aplicadas["status"] = Status.INCOMPLETA
        aplicadas["motivo_incompleta"] = "; ".join(faltando)

    # Recalcula a divergência de CNPJ com os valores corrigidos.
    # Informativo: só atualiza a coluna da planilha.
    valores_finais = {**atual, **aplicadas}
    aplicadas["cnpj_divergente"] = _calcular_cnpj_divergente(
        valores_finais.get("cnpj_guia"),
        valores_finais.get("cnpj_comprovante"),
    )

    with db.cursor() as cur:
        sets = ",".join(f"{k}=?" for k in aplicadas)
        cur.execute(
            f"UPDATE reembolsos SET {sets}, data_atualizacao=? WHERE numero_remessa=?",
            list(aplicadas.values())
            + [datetime.now().isoformat(timespec="seconds"), remessa],
        )

    log.info(
        "Correções aplicadas em %s: %s | status %s",
        remessa,
        ", ".join(corrigidos.keys()),
        aplicadas["status"],
    )

    return {
        "ok": True,
        "remessa": remessa,
        "campos_corrigidos": list(corrigidos.keys()),
        "status": aplicadas["status"],
        "faltando": faltando,
    }'''.split("\n")

linhas[ini:fim] = NOVO
src = "\n".join(linhas)

ast.parse(src)
bak = Path("pipeline_antes_mapa.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("MAPA_NOMES_COLUNA inserido; campos validados contra PRAGMA table_info.")
print("backup:", bak.name)
