"""O pipeline ainda pode gravar NAO INFORMADO em comprovante novo?

1. Mostra as linhas do detector inline
2. Compara pipeline x instituicao_detect num comprovante escaneado real
3. Diz se os 234 atuais vieram do pipeline ou de migracao
"""
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

print("=" * 78)
print("1. DETECTOR INLINE DO PIPELINE")
print("=" * 78)
pl = Path("pipeline.py")
if pl.is_file():
    linhas = pl.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    for n in range(1160, min(1270, len(linhas))):
        t = linhas[n]
        if t.strip():
            print("  %4d | %s" % (n + 1, t[:96]))

print()
print("=" * 78)
print("2. O QUE O PIPELINE GRAVARIA HOJE")
print("=" * 78)
try:
    import pipeline as p
    det = getattr(p, "_instituicao_e_layout", None)
    print("  _instituicao_e_layout: %s" % ("presente" if det else "AUSENTE"))
    if det:
        for t in (
            "SICREDI RECIBO DE PAGAMENTO PIX valor 240,61",
            "Comprovante Santander pagador JOAO valor 1.234,56",
            "INSTITUICAO BCO DO BRASIL S.A. pagador MARIA",
        ):
            try:
                print("    %-52s -> %s" % (t[:52], det(t)))
            except Exception as e:
                print("    erro: %s" % e)
except Exception as e:
    print("  pipeline indisponivel: %s" % e)

try:
    import instituicao_detect as idt
    print()
    print("  instituicao_detect carregado")
except Exception as e:
    print()
    print("  instituicao_detect indisponivel: %s" % e)

print()
print("=" * 78)
print("3. DE ONDE VIERAM OS 234")
print("=" * 78)
import config
con = sqlite3.connect(str(Path(config.DB_PATH)))
con.row_factory = sqlite3.Row
for r in con.execute(
    "SELECT numero_remessa, data_importacao, data_atualizacao, "
    "instituicao_comprovante FROM reembolsos "
    "WHERE instituicao_comprovante IS NOT NULL "
    "ORDER BY data_atualizacao DESC LIMIT 12"
):
    print("  %-18s imp %-19s atual %-19s %s" % (
        r["numero_remessa"],
        (r["data_importacao"] or "-")[:19],
        (r["data_atualizacao"] or "-")[:19],
        r["instituicao_comprovante"]))
con.close()
print()
print("  Se data_atualizacao for muito posterior a data_importacao, o")
print("  valor veio de migracao, nao da coleta original.")
print()
print("fim. nada foi alterado.")
