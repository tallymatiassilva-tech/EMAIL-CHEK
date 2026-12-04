from pathlib import Path
import ast

ARQ = Path("pipeline.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "CAMPOS_CONTROLE" in src:
    raise SystemExit("ABORTADO: patch ja aplicado.")
if "MAPA_NOMES_COLUNA" not in src:
    raise SystemExit("ABORTADO: aplique antes o patch do mapa de campos.")

HELPER = '''CAMPOS_CONTROLE = {
    # Nunca entram na marca manual: sao estado, nao dado do documento.
    "id",
    "numero_remessa",
    "status",
    "score",
    "data_importacao",
    "data_atualizacao",
    "campos_estado",
    "campos_manuais",
    "motivo_incompleta",
    "cnpj_divergente",
    "caminho_guia",
    "caminho_comp_jadlog",
    "caminho_comp_cliente",
}

# Colunas editaveis na tela que nao estao em NOMES_CAMPOS.
CAMPOS_EXTRA = {"uf"}


def _ler_campos_manuais(remessa: str) -> dict:
    """Campos corrigidos a mao, como {coluna: valor}.

    Devolve {} quando a remessa nao existe, a coluna nao existe ou o JSON
    esta corrompido. Falhar aqui nao pode derrubar o pipeline.
    """
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT campos_manuais FROM reembolsos WHERE numero_remessa=?",
                (remessa,),
            )
            linha = cur.fetchone()
    except Exception:
        return {}
    if not linha:
        return {}

    try:
        bruto = linha["campos_manuais"]
    except (TypeError, KeyError, IndexError):
        try:
            bruto = linha[0]
        except (TypeError, IndexError):
            return {}

    if not bruto:
        return {}
    try:
        dados = json.loads(bruto)
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(dados, dict):
        return {}
    return {k: v for k, v in dados.items() if k not in CAMPOS_CONTROLE}


def limpar_campos_manuais(remessa: str, campos=None) -> dict:
    """Remove a marca manual, total ou por campo.

    Use depois de corrigir a regra de leitura do PDF: enquanto a marca
    existir, o valor digitado continua vencendo o OCR.
    """
    atuais = _ler_campos_manuais(remessa)
    if not atuais:
        return {"ok": True, "removidos": []}

    if campos is None:
        restantes = {}
        removidos = sorted(atuais)
    else:
        alvo = set(campos)
        restantes = {k: v for k, v in atuais.items() if k not in alvo}
        removidos = sorted(k for k in atuais if k in alvo)

    with db.cursor() as cur:
        cur.execute(
            "UPDATE reembolsos SET campos_manuais=?, data_atualizacao=? "
            "WHERE numero_remessa=?",
            (
                json.dumps(restantes, ensure_ascii=False) if restantes else None,
                datetime.now().isoformat(timespec="seconds"),
                remessa,
            ),
        )
    log.info("Campos manuais de %s limpos: %s", remessa, ", ".join(removidos) or "nenhum")
    return {"ok": True, "removidos": removidos}


'''

A1 = "def _montar_registro("
A2 = '    registro["cnpj_divergente"] = _calcular_cnpj_divergente('
A3 = '    aplicadas["campos_estado"] = json.dumps(estados, ensure_ascii=False)'
A4 = "    campos_validos = set(NOMES_CAMPOS.keys())"

for nome, a in (("A1", A1), ("A2", A2), ("A3", A3), ("A4", A4)):
    n = src.count(a)
    if n != 1:
        raise SystemExit("ABORTADO: ancora %s encontrada %dx." % (nome, n))

N2 = '''    # Correcao feita a mao vence a leitura do PDF. Sem isso, um
    # reprocessar sobrescrevia o valor digitado na tela com o texto do
    # OCR — que era exatamente o que estava errado.
    manuais = _ler_campos_manuais(remessa)
    if manuais:
        registro.update(manuais)
        if "cnpj_guia" in manuais and "cnpj_cliente" not in manuais:
            registro["cnpj_cliente"] = manuais["cnpj_guia"]

    # Comparação de CNPJ feita aqui, não só no persistence.
    # O resultado é informativo: vai para a planilha, não decide nada.
    registro["cnpj_divergente"] = _calcular_cnpj_divergente('''

N3 = '''    aplicadas["campos_estado"] = json.dumps(estados, ensure_ascii=False)

    # Marca os campos corrigidos a mao. O reprocessamento respeita esta
    # lista: o valor digitado prevalece sobre a nova leitura do PDF.
    _manuais = _ler_campos_manuais(remessa)
    _manuais.update({k: v for k, v in aplicadas.items() if k not in CAMPOS_CONTROLE})
    aplicadas["campos_manuais"] = json.dumps(_manuais, ensure_ascii=False, default=str)'''

src = src.replace(A1, HELPER + A1)
src = src.replace(A2, N2)
src = src.replace(A3, N3)
src = src.replace(A4, "    campos_validos = set(NOMES_CAMPOS.keys()) | CAMPOS_EXTRA")

ast.parse(src)
bak = Path("pipeline_antes_manuais.py.bak")
bak.write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("sintaxe OK")
print("marca manual inserida; uf liberado para correcao.")
