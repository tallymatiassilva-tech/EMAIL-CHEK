from pathlib import Path

ARQ = Path("pdf_reader.py")
raw = ARQ.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")


def troca(src, antigo, novo, nome):
    n = src.count(antigo)
    if n != 1:
        raise SystemExit(
            f"ABORTADO: bloco '{nome}' encontrado {n}x (esperado 1). Nada foi gravado."
        )
    print(f"  ok  {nome}")
    return src.replace(antigo, novo)


# --- 1. moeda do OCR + linhas de tarifa proibidas ---
antigo = '''def _linha_proibida(linha: str) -> bool:
    """Indica se a linha contém número que não pode ser valor monetário."""
    baixa = _sem_acento(linha.lower())
    return any(p in baixa for p in LINHAS_PROIBIDAS_VALOR)'''

novo = r'''LINHAS_EXTRA_PROIBIDAS_VALOR = (
    "tarifada",
    "tarifa",
    "valor maximo",
    "valor definitivo",
    "valor minimo",
)


def _corrigir_moeda_ocr(texto: str) -> str:
    """Conserta o simbolo de moeda que o OCR deturpa.

    O Tesseract troca o cifrao por S, 5 ou E: "R$ 28,47" sai "RS 28,47".
    Sem isso o valor real do comprovante nunca e reconhecido.
    """
    return re.sub(r"(?i)\bR\s*(?:\$|S|5|E)\s*(?=\d)", "R$ ", texto)


def _linha_proibida(linha: str) -> bool:
    """Indica se a linha contém número que não pode ser valor monetário."""
    baixa = _sem_acento(linha.lower())
    if any(p in baixa for p in LINHAS_PROIBIDAS_VALOR):
        return True
    return any(p in baixa for p in LINHAS_EXTRA_PROIBIDAS_VALOR)'''

src = troca(src, antigo, novo, "_linha_proibida + _corrigir_moeda_ocr")

# --- 2. valor: normaliza moeda e tenta o rotulo do topo antes dos demais ---
antigo = '''    campos = {}

    campos["valor_reembolso"] = _buscar_valor_por_rotulo(
        texto, ROTULOS_VALOR_CLIENTE, rotulo_log, "valor_reembolso"
    )'''

novo = '''    texto = _corrigir_moeda_ocr(texto)
    campos = {}

    campos["valor_reembolso"] = _buscar_valor_por_rotulo(
        texto,
        (r"comprovante\\s*bb",) + ROTULOS_VALOR_CLIENTE,
        rotulo_log,
        "valor_reembolso",
    )'''

src = troca(src, antigo, novo, "valor_reembolso")

# --- 3. data: usa a linha 'Comprovante emitido em' ---
antigo = '''    campos["data_reembolso"] = _buscar_data_por_rotulo(
        texto, ROTULOS_DATA_CLIENTE, rotulo_log, "data_reembolso"
    )'''

novo = '''    campos["data_reembolso"] = _buscar_data_por_rotulo(
        texto,
        (r"comprovante\\s*emitido\\s*em",) + ROTULOS_DATA_CLIENTE,
        rotulo_log,
        "data_reembolso",
    )'''

src = troca(src, antigo, novo, "data_reembolso")

# --- 4. autenticacao, que existe no texto e nao era extraida ---
antigo = '''    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)

    return campos'''

novo = '''    campos["nome_pagador"] = _buscar_nome_pagador(texto, rotulo_log)
    campos["autenticacao"] = _buscar_autenticacao(texto, rotulo_log)

    return campos'''

src = troca(src, antigo, novo, "autenticacao")

# --- grava com backup ---
Path("pdf_reader_antes_valor.py.bak").write_bytes(raw)
ARQ.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("\npdf_reader.py atualizado. Backup: pdf_reader_antes_valor.py.bak")
