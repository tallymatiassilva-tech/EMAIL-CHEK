"""Onde o registro e montado antes do upsert.

1. Nome e linha da funcao de database.py que faz o INSERT INTO reembolsos.
2. Quem chama essa funcao e com qual dicionario.
3. Campos que a extracao devolve e que a tabela nao tem coluna homonima.
4. Confirmacao do campo novo nos 3 PIX e num comprovante Jadlog.

Somente leitura.
"""
import inspect
import re
from pathlib import Path

import database as db

print("=" * 78)
print("1. FUNCAO QUE FAZ O UPSERT")
print("=" * 78)
fonte_db = Path("database.py").read_text(encoding="utf-8-sig", errors="ignore")
linhas_db = fonte_db.splitlines()
for i, linha in enumerate(linhas_db, 1):
    if re.search(r"INSERT\s+INTO\s+reembolsos", linha, re.I):
        for j in range(i - 1, -1, -1):
            if linhas_db[j].startswith("def "):
                print("  funcao: %s  (L%d)" % (linhas_db[j].strip()[:70], j + 1))
                break
        break

print()
print("=" * 78)
print("2. QUEM CHAMA ESSA FUNCAO")
print("=" * 78)
nomes = [n for n in dir(db) if not n.startswith("_")]
candidatos = [n for n in nomes if re.search(r"inser|salvar|upsert|gravar", n, re.I)]
print("  funcoes candidatas em database:", candidatos)
print()
for arq in sorted(Path(".").glob("*.py")):
    if arq.name.startswith(("patch_", "ver_", "raiox_", "diagnos", "conferir",
                            "ler_", "analisar_", "preparar_")):
        continue
    try:
        texto = arq.read_text(encoding="utf-8-sig", errors="ignore")
    except Exception:
        continue
    for i, linha in enumerate(texto.splitlines(), 1):
        if any(("db." + c + "(") in linha or ("database." + c + "(") in linha
               for c in candidatos):
            print("  %-22s L%-5d %s" % (arq.name, i, linha.strip()[:76]))

print()
print("=" * 78)
print("3. CAMPOS DA EXTRACAO SEM COLUNA HOMONIMA")
print("=" * 78)
with db.cursor() as cur:
    cur.execute("PRAGMA table_info(reembolsos)")
    colunas = {r["name"] for r in cur.fetchall()}
extraidos = ("autenticacao", "nosso_numero", "id_transacao", "nome_pagador",
             "beneficiario", "numero_guia", "uf", "tributo")
for campo in extraidos:
    print("  %-18s coluna direta? %-6s  candidata: %s"
          % (campo, campo in colunas,
             campo + "_jadlog" if campo + "_jadlog" in colunas
             else (campo + "_cliente" if campo + "_cliente" in colunas else "-")))

print()
print("=" * 78)
print("4. O CAMPO NOVO NA EXTRACAO")
print("=" * 78)
import pdf_reader
casos = [
    ("18170500879259", "caminho_comp_cliente", "COMPROVANTE_REEMBOLSO"),
    ("18170500879431", "caminho_comp_cliente", "COMPROVANTE_REEMBOLSO"),
    ("18170500877761", "caminho_comp_cliente", "COMPROVANTE_REEMBOLSO"),
    ("18170500879259", "caminho_comp_jadlog", "COMPROVANTE_JADLOG"),
]
for remessa, chave, tipo in casos:
    reg = db.buscar_por_remessa(remessa) or {}
    caminho = reg.get(chave)
    if not caminho or not Path(str(caminho)).is_file():
        print("  %-18s %-18s arquivo ausente" % (remessa, tipo))
        continue
    try:
        d = pdf_reader.extrair_por_tipo(Path(str(caminho)), tipo)
    except Exception as e:
        print("  %-18s %-18s erro: %s" % (remessa, tipo, e))
        continue
    print("  %-18s %-18s id_transacao=%-38s autenticacao=%s nosso_numero=%s"
          % (remessa, tipo,
             str(d.get("id_transacao"))[:38],
             str(d.get("autenticacao"))[:16],
             str(d.get("nosso_numero"))[:16]))
