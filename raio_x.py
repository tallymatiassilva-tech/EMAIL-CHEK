"""Raio-X do sistema. Coleta tudo e imprime de uma vez."""
import ast
import importlib
import inspect
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def titulo(texto):
    print()
    print("=" * 66)
    print(f" {texto}")
    print("=" * 66)


# ---------------------------------------------------------------- 1
titulo("1. MODULOS — import e sintaxe")

MODULOS = [
    "config", "database", "pipeline", "persistence", "export_excel",
    "tela_revisar", "conciliation_engine", "layout_cache", "pdf_reader",
    "ocr_engine", "document_classifier", "excel_reader",
    "outlook_reader", "reprocessar", "reprocessar_fila",
    "resolver_revisao", "backup", "auditar",
]

carregados = {}
for nome in MODULOS:
    try:
        carregados[nome] = importlib.import_module(nome)
        print(f"[ OK ] {nome}")
    except Exception as e:
        print(f"[FALHA] {nome}: {type(e).__name__}: {e}")


# ---------------------------------------------------------------- 2
titulo("2. ARQUIVOS DO PROJETO")

INTERESSA = [
    "app.py", "pipeline.py", "export_excel.py", "tela_revisar.py",
    "persistence.py", "database.py", "config.py", "conciliation_engine.py",
    "layout_cache.py", "pdf_reader.py", "ocr_engine.py",
    "document_classifier.py", "excel_reader.py", "outlook_reader.py",
    "reprocessar.py", "reprocessar_fila.py", "resolver_revisao.py",
    "backup.py",
]
for nome in INTERESSA:
    p = Path(nome)
    if not p.is_file():
        print(f"[FALTA] {nome}")
        continue
    try:
        ast.parse(p.read_text(encoding="utf-8"))
        print(f"[ OK ] {nome:24} {p.stat().st_size:>7} bytes")
    except SyntaxError as e:
        print(f"[ERRO] {nome}: linha {e.lineno}: {e.msg}")


# ---------------------------------------------------------------- 3
titulo("3. BANCO — tabelas e colunas")

try:
    import database as db
    with db.cursor() as cur:
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tabelas = [r[0] for r in cur.fetchall()]
        for t in tabelas:
            cur.execute(f'SELECT COUNT(*) FROM "{t}"')
            qtd = cur.fetchone()[0]
            print(f"  {t:26} {qtd:>6} linha(s)")

        print("\n  colunas de reembolsos:")
        cur.execute("PRAGMA table_info(reembolsos)")
        colunas_banco = []
        for linha in cur.fetchall():
            colunas_banco.append(linha[1])
        print("   ", ", ".join(colunas_banco))
except Exception as e:
    colunas_banco = []
    print(f"[FALHA] {e}")


# ---------------------------------------------------------------- 4
titulo("4. COLUNAS DO EXCEL x COLUNAS DO BANCO")

try:
    import export_excel as ex
    usadas = {c[0] for c in ex.COLUNAS}
    faltando = sorted(c for c in usadas if colunas_banco and c not in colunas_banco)
    if faltando:
        print("  Colunas que o Excel pede e o banco nao tem:")
        for c in faltando:
            print(f"    [FALTA] {c}")
    else:
        print("  Todas as colunas existem na tabela.")

    print(f"\n  CAMPOS_MARCAVEIS: {len(ex.CAMPOS_MARCAVEIS)} campo(s)")
    print("   ", ", ".join(sorted(ex.CAMPOS_MARCAVEIS)))
except Exception as e:
    print(f"[FALHA] {e}")


# ---------------------------------------------------------------- 5
titulo("5. CAMPOS QUE O PIPELINE GRAVA")

try:
    import pipeline
    fonte = Path("pipeline.py").read_text(encoding="utf-8")
    gravados = []
    for chave in (
        "valor_guia", "data_vencimento", "data_emissao", "numero_guia",
        "numero_nf", "tributo", "cliente", "tomador", "uf",
        "cnpj_guia", "valor_pago_jadlog", "data_pagamento_jadlog",
        "valor_reembolso_cliente", "data_reembolso_cliente",
        "cnpj_comprovante", "dias_reembolso",
    ):
        marca = f'"{chave}"'
        print(f"  [{' OK ' if marca in fonte else 'NAO'}] {chave}")
except Exception as e:
    print(f"[FALHA] {e}")


# ---------------------------------------------------------------- 6
titulo("6. persistence — funcoes esperadas pelo export")

try:
    import persistence as ps
    esperadas = [
        "listar", "estatisticas_por_status", "estatisticas_por_camada",
        "salvar_resultado",
    ]
    for nome in esperadas:
        print(f"  [{' OK ' if hasattr(ps, nome) else 'FALTA'}] {nome}")
    if hasattr(ps, "estatisticas_por_status"):
        print("   por_status:", ps.estatisticas_por_status())
    if hasattr(ps, "estatisticas_por_camada"):
        print("   por_camada:", ps.estatisticas_por_camada())
except Exception as e:
    print(f"[FALHA] {type(e).__name__}: {e}")


# ---------------------------------------------------------------- 7
titulo("7. PENDENCIAS E STATUS")

try:
    import pipeline
    print(pipeline.contar_pendencias())
except Exception as e:
    print(f"[FALHA] {e}")

try:
    import database as db
    with db.cursor() as cur:
        cur.execute(
            "SELECT status, COUNT(*) FROM reembolsos GROUP BY status "
            "ORDER BY COUNT(*) DESC"
        )
        for s, n in cur.fetchall():
            print(f"  {str(s):28} {n}")
except Exception as e:
    print(f"[FALHA] {e}")


# ---------------------------------------------------------------- 8
titulo("8. PATCHES — aplicados?")

app_fonte = Path("app.py").read_text(encoding="utf-8") if Path("app.py").is_file() else ""
ex_fonte = Path("export_excel.py").read_text(encoding="utf-8") if Path("export_excel.py").is_file() else ""

CHECAGENS = [
    ("app.py", "if visao ==", app_fonte, False),
    ("app.py", "tela_revisar.main()", app_fonte, True),
    ("app.py", "_remessas_com_arquivo_novo", app_fonte, True),
    ("app.py", "_gravar_controle", app_fonte, True),
    ("export_excel.py", "ALIAS_ESTADO", ex_fonte, True),
    ("export_excel.py", "_wb_vazio", ex_fonte, True),
    ("export_excel.py", "por_status = ps.estatisticas_por_status()", ex_fonte, True),
    ("export_excel.py", "%Y%m%d_%H%M%S", ex_fonte, True),
]
for arquivo, marca, texto, esperado in CHECAGENS:
    achou = marca in texto
    ok = achou == esperado
    estado = "OK" if ok else "PENDENTE"
    print(f"  [{estado:7}] {arquivo:16} {marca[:44]}")


# ---------------------------------------------------------------- 9
titulo("9. ultimo_processamento")

try:
    from config import PASTA_ANEXOS_PADRAO
    controle = Path(PASTA_ANEXOS_PADRAO) / ".ultimo_processamento"
    print(f"  caminho: {controle}")
    if controle.is_file():
        print(f"  conteudo: {json.loads(controle.read_text(encoding='utf-8').strip())}")
    else:
        print("  nao existe")
except Exception as e:
    print(f"[FALHA] {e}")
