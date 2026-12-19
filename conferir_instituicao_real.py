"""A instituicao falta porque nao ha comprovante, ou porque a leitura falha?

1. Cruzamento: instituicao preenchida x comprovante do cliente presente
2. Status das remessas sem instituicao
3. Os casos com comprovante MAS sem instituicao (perda real)
4. Bloco duplicado no pipeline (linhas 1320-1340)
5. Especificacao de colunas do export_excel
"""
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import config
    DB = Path(config.DB_PATH)
except Exception:
    DB = Path("data") / "reembolsos.db"

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

print("=" * 78)
print("1. CRUZAMENTO: instituicao x comprovante do cliente")
print("=" * 78)

q = """
SELECT
  CASE WHEN caminho_comp_cliente IS NULL
            OR TRIM(caminho_comp_cliente) = '' THEN 'sem_comprovante'
       ELSE 'com_comprovante' END AS tem_comp,
  CASE WHEN instituicao_comprovante IS NULL
            OR TRIM(instituicao_comprovante) = '' THEN 'sem_instituicao'
       ELSE 'com_instituicao' END AS tem_inst,
  COUNT(*) AS n
FROM reembolsos
GROUP BY tem_comp, tem_inst
ORDER BY tem_comp, tem_inst
"""
tabela = {}
for r in con.execute(q):
    tabela[(r["tem_comp"], r["tem_inst"])] = r["n"]
    print("  %-16s %-16s %d" % (r["tem_comp"], r["tem_inst"], r["n"]))

sem_comp = tabela.get(("sem_comprovante", "sem_instituicao"), 0)
com_comp_sem_inst = tabela.get(("com_comprovante", "sem_instituicao"), 0)
com_comp_com_inst = tabela.get(("com_comprovante", "com_instituicao"), 0)
sem_comp_com_inst = tabela.get(("sem_comprovante", "com_instituicao"), 0)

print()
total_com_comp = com_comp_sem_inst + com_comp_com_inst
if total_com_comp:
    print("  remessas COM comprovante : %d" % total_com_comp)
    print("    com instituicao lida   : %d (%.1f%%)"
          % (com_comp_com_inst, com_comp_com_inst / total_com_comp * 100))
    print("    SEM instituicao        : %d (%.1f%%)"
          % (com_comp_sem_inst, com_comp_sem_inst / total_com_comp * 100))
print("  remessas SEM comprovante : %d" % (sem_comp + sem_comp_com_inst))
if sem_comp_com_inst:
    print("    destas, COM instituicao: %d (estranho: como?)" % sem_comp_com_inst)

print()
print("=" * 78)
print("2. STATUS DAS QUE NAO TEM INSTITUICAO")
print("=" * 78)
for r in con.execute("""
    SELECT status, COUNT(*) AS n
    FROM reembolsos
    WHERE instituicao_comprovante IS NULL
       OR TRIM(instituicao_comprovante) = ''
    GROUP BY status ORDER BY n DESC
"""):
    print("  %-28s %d" % (r["status"], r["n"]))

print()
print("=" * 78)
print("3. PERDA REAL: tem comprovante, nao tem instituicao")
print("=" * 78)
orfaos = [dict(r) for r in con.execute("""
    SELECT numero_remessa, status, caminho_comp_cliente,
           layout_comprovante, instituicao_comprovante
    FROM reembolsos
    WHERE caminho_comp_cliente IS NOT NULL
      AND TRIM(caminho_comp_cliente) <> ''
      AND (instituicao_comprovante IS NULL
           OR TRIM(instituicao_comprovante) = '')
    ORDER BY numero_remessa
""")]
print("  total: %d" % len(orfaos))
for r in orfaos[:25]:
    p = Path(r["caminho_comp_cliente"])
    print("    %-18s %-22s existe=%s" % (
        r["numero_remessa"], (r["status"] or "")[:22], p.is_file()))

print()
print("=" * 78)
print("4. PIPELINE: o bloco esta duplicado?")
print("=" * 78)
pl = Path("pipeline.py")
if pl.is_file():
    linhas = pl.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    for n in range(1319, min(1342, len(linhas))):
        print("  %4d | %s" % (n + 1, linhas[n]))
    txt = "\n".join(linhas)
    print()
    print("  ocorrencias de _instituicao_e_layout: %d"
          % txt.count("_instituicao_e_layout"))

print()
print("=" * 78)
print("5. EXPORT_EXCEL: como a coluna e declarada")
print("=" * 78)
ex = Path("export_excel.py")
if ex.is_file():
    linhas = ex.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    for n in range(84, min(120, len(linhas))):
        print("  %4d | %s" % (n + 1, linhas[n]))
    txt = "\n".join(linhas)
    print()
    print("  export_excel exporta %d colunas declaradas" % txt.count('", '))

con.close()
print()
print("fim. nada foi alterado.")
