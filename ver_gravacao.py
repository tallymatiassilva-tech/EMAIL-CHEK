"""Onde o registro nasce e o que ele pode gravar.

1. salvar_resultado completo (as 125 linhas).
2. Todo INSERT INTO reembolsos do projeto, com o dict que monta a linha.
3. O que a extracao devolve e que nenhuma coluna recebe.
4. A remessa que tem autenticacao preenchida, para saber de onde veio.

Somente leitura.
"""
import inspect
import re
from pathlib import Path

import database as db
import persistence
import pdf_reader
from config import TipoDoc

print("=" * 78)
print("1. salvar_resultado (completo)")
print("=" * 78)
print(inspect.getsource(persistence.salvar_resultado))

print("=" * 78)
print("2. ONDE O REGISTRO NASCE (INSERT INTO reembolsos)")
print("=" * 78)
for arq in sorted(Path(".").glob("*.py")):
    if arq.name.startswith(("patch_", "ver_", "raiox_", "diagnos", "conferir",
                            "ler_", "analisar_", "preparar_")):
        continue
    try:
        linhas = arq.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    except Exception:
        continue
    for i, linha in enumerate(linhas, 1):
        if re.search(r"INSERT\s+(?:OR\s+\w+\s+)?INTO\s+reembolsos", linha, re.I):
            print()
            print("  %s  L%d" % (arq.name, i))
            ini = max(0, i - 30)
            fim = min(len(linhas), i + 8)
            for j in range(ini, fim):
                marca = ">>" if j == i - 1 else "  "
                texto = linhas[j].rstrip()
                if texto.strip():
                    print("  %s %4d | %s" % (marca, j + 1, texto[:84]))

print()
print("=" * 78)
print("3. CAMPOS EXTRAIDOS QUE NENHUMA COLUNA RECEBE")
print("=" * 78)
with db.cursor() as cur:
    cur.execute("PRAGMA table_info(reembolsos)")
    colunas = {r["name"] for r in cur.fetchall()}
print("  colunas na tabela:", len(colunas))
for campo in ("autenticacao", "id_transacao", "nome_pagador",
              "numero_guia", "nosso_numero", "autenticacao_jadlog",
              "nosso_numero_jadlog", "autenticacao_cliente",
              "id_transacao_cliente"):
    print("    %-24s coluna existe? %s" % (campo, campo in colunas))

print()
print("=" * 78)
print("4. DE ONDE VEM O 1/943")
print("=" * 78)
with db.cursor() as cur:
    cur.execute(
        "SELECT numero_remessa, status, autenticacao_cliente, "
        "autenticacao_jadlog, nosso_numero_jadlog FROM reembolsos "
        "WHERE (autenticacao_cliente IS NOT NULL AND TRIM(autenticacao_cliente) <> '') "
        "OR (autenticacao_jadlog IS NOT NULL AND TRIM(autenticacao_jadlog) <> '') "
        "OR (nosso_numero_jadlog IS NOT NULL AND TRIM(nosso_numero_jadlog) <> '')"
    )
    for r in cur.fetchall():
        print("  %-18s %-20s" % (r["numero_remessa"], r["status"]))
        print("     autenticacao_cliente:", r["autenticacao_cliente"])
        print("     autenticacao_jadlog :", r["autenticacao_jadlog"])
        print("     nosso_numero_jadlog :", r["nosso_numero_jadlog"])
        try:
            hist = persistence.historico_remessa(r["numero_remessa"]) or []
            for ev in hist:
                print("     hist: %s -> %s | %s"
                      % (ev.get("status_anterior"), ev.get("status_novo"),
                         str(ev.get("motivo") or "")[:40]))
        except Exception as e:
            print("     historico indisponivel:", e)
