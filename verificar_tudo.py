"""Verificação completa do sistema após as correções de CNPJ."""

import ast
import importlib
import sys
from pathlib import Path

OK, FALHA, AVISO = "[ OK ]", "[FALHA]", "[AVISO]"
problemas = []


def titulo(t):
    print(f"\n{'=' * 62}\n{t}\n{'=' * 62}")


def falha(m):
    problemas.append(m)
    print(f"{FALHA} {m}")


# ---------------------------------------------------------------- 1. CONFIG
titulo("1. CONFIG — CNPJ FORA DOS OBRIGATÓRIOS")
cfg = importlib.import_module("config")
obrig = {c for cs in cfg.CAMPOS_OBRIGATORIOS.values() for c in cs}

if "cnpj" in obrig:
    falha("cnpj ainda está em CAMPOS_OBRIGATORIOS")
else:
    print(f"{OK} cnpj fora de CAMPOS_OBRIGATORIOS")

if "cnpj_pagador" in obrig:
    falha("cnpj_pagador ainda está em CAMPOS_OBRIGATORIOS")
else:
    print(f"{OK} cnpj_pagador fora de CAMPOS_OBRIGATORIOS")

print(f"        obrigatórios: {sorted(obrig)}")

# NOMES_CAMPOS precisa manter o cnpj (rótulo da tela e correção manual)
if "cnpj" in cfg.NOMES_CAMPOS and "cnpj_pagador" in cfg.NOMES_CAMPOS:
    print(f"{OK} NOMES_CAMPOS mantém os rótulos de CNPJ")
else:
    falha("NOMES_CAMPOS perdeu o rótulo de CNPJ — a tela quebra")

# Resíduo de status antigo
if cfg.Status.DIV_CNPJ in cfg.STATUS_EM_REVISAO:
    print(f"{AVISO} DIV_CNPJ ainda em STATUS_EM_REVISAO (afeta só registros antigos)")
else:
    print(f"{OK} DIV_CNPJ fora de STATUS_EM_REVISAO")


# -------------------------------------------------------------- 2. CÓDIGO
titulo("2. PIPELINE — CÓDIGO FONTE")
src = Path("pipeline.py").read_text(encoding="utf-8")
tree = ast.parse(src)


def fonte(nome):
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == nome:
            return ast.get_source_segment(src, n) or ""
    return None


# 2.1 constante do filtro existe
if "CAMPOS_COM_PENDENCIA" in src:
    print(f"{OK} CAMPOS_COM_PENDENCIA definida")
else:
    falha("CAMPOS_COM_PENDENCIA não existe — as 953 pendências continuam")

# 2.2 loop de _pendencias_de_campo íntegro
corpo = fonte("_pendencias_de_campo")
if corpo is None:
    falha("_pendencias_de_campo não encontrada")
else:
    tem_loop = any(
        isinstance(n, ast.For)
        and isinstance(n.iter, ast.Call)
        and getattr(n.iter.func, "attr", None) == "items"
        and getattr(n.iter.func.value, "id", None) == "mapa_estados"
        for n in ast.walk(ast.parse(corpo))
    )
    if tem_loop:
        print(f"{OK} for campo, estado in mapa_estados.items() presente")
    else:
        falha("o loop sobre mapa_estados sumiu — função quebrada")

    if "CAMPOS_COM_PENDENCIA" in corpo:
        print(f"{OK} filtro aplicado dentro de _pendencias_de_campo")
    else:
        falha("filtro CAMPOS_COM_PENDENCIA não está dentro da função")

# 2.3 guia ausente reprova
corpo = fonte("conferir_remessa") or ""
if "Guia fiscal" in corpo and "tipos_presentes" in corpo:
    print(f"{OK} conferir_remessa exige a guia")
else:
    falha("conferir_remessa não exige guia — remessa sem guia passa como completa")

# 2.4 filtro de pastas
if "IGNORAR_PASTAS" in src and "_tem_documentos" in src:
    print(f"{OK} IGNORAR_PASTAS e _tem_documentos presentes")
else:
    falha("filtro de pastas ausente — lote volta a varrer .git e .venv")

# 2.5 sintaxe de todos os módulos
titulo("3. MÓDULOS — COMPILAÇÃO")
for arq in sorted(Path(".").glob("*.py")):
    try:
        compile(arq.read_text(encoding="utf-8"), arq.name, "exec")
    except SyntaxError as e:
        falha(f"{arq.name}: SyntaxError linha {e.lineno}: {e.msg}")
        continue
print(f"{OK} todos os .py compilam")


# ---------------------------------------------------------------- 4. BANCO
titulo("4. BANCO — STATUS E RESÍDUOS")
import database as db

LIXO = (".git", ".venv", "__pycache__", "cd", "data", "logs", "Tesseract-OCR", "ui")
marc = ",".join("?" for _ in LIXO)

with db.cursor() as cur:
    cur.execute(
        "SELECT status, count(*) FROM reembolsos GROUP BY status ORDER BY 2 DESC"
    )
    linhas = cur.fetchall()

    cur.execute("SELECT count(*) FROM reembolsos")
    total = cur.fetchone()[0]

    cur.execute(
        f"SELECT count(*) FROM reembolsos WHERE numero_remessa IN ({marc})", LIXO
    )
    lixo_qtd = cur.fetchone()[0]

    cur.execute(
        "SELECT count(*) FROM reembolsos WHERE status = ?", (cfg.Status.DIV_CNPJ,)
    )
    div_cnpj = cur.fetchone()[0]

print(f"        total de remessas: {total}")
for status, qtd in linhas:
    marca = "  <-- resíduo" if status == cfg.Status.DIV_CNPJ and qtd else ""
    print(f"        {str(status):32} {qtd:5}{marca}")

if lixo_qtd:
    falha(f"{lixo_qtd} remessa(s) de lixo no banco — rodar limpeza")
else:
    print(f"{OK} nenhuma remessa de lixo no banco")

if div_cnpj:
    print(
        f"{AVISO} {div_cnpj} remessa(s) em DIVERGENCIA_CNPJ — precisam ser reclassificadas"
    )
else:
    print(f"{OK} nenhuma remessa em DIVERGENCIA_CNPJ")


# ----------------------------------------------------------- 5. PENDÊNCIAS
titulo("5. PENDÊNCIAS — CNPJ NA FILA?")
pl = importlib.import_module("pipeline")
pends = pl.listar_pendencias()

campo_cnpj = [
    p
    for p in pends
    if p.get("tipo_pendencia") == cfg.PEND_CAMPO
    and "cnpj" in str(p.get("campo", "")).lower()
]
div_cnpj_pend = [
    p
    for p in pends
    if p.get("tipo_pendencia") == cfg.PEND_DIVERGENCIA
    and "cnpj" in str(p.get("descricao", "")).lower()
]

print(f"        total de pendências: {len(pends)}")

if campo_cnpj:
    falha(f"{len(campo_cnpj)} pendência(s) de CAMPO ainda com CNPJ")
    for p in campo_cnpj[:3]:
        print(f"        remessa {p.get('numero_remessa')}: {p.get('descricao')}")
else:
    print(f"{OK} nenhuma pendência de CAMPO gerada por CNPJ")

if div_cnpj_pend:
    falha(f"{len(div_cnpj_pend)} pendência(s) de DIVERGENCIA com CNPJ")
else:
    print(f"{OK} nenhuma divergência gerada por CNPJ")

cont = pl.contar_pendencias()
print(f"        por tipo: {cont}")


# --------------------------------------------------------------- RESUMO
titulo("RESUMO")
if problemas:
    print(f"{len(problemas)} problema(s):\n")
    for i, p in enumerate(problemas, 1):
        print(f"{i:>2}. {p}")
    sys.exit(1)
print("Nenhum problema encontrado.")
