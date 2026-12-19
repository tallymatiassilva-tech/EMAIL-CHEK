"""Gera telas/baixas.json conforme as colunas reais do banco.

LE
  PRAGMA table_info(reembolsos)  -> colunas existentes
  sqlite_master                  -> se a view vw_reembolsos existe

DECIDE
  baixa_em / baixa_protocolo / baixa_obs presentes?
      sim -> inclui na tabela e no formulario
      nao -> JSON sem baixa, e avisa o comando para migrar
  vw_reembolsos existe?
      sim -> fonte.sql aponta para a view, para a coluna "baixa" aparecer
      nao -> fonte.sql aponta para reembolsos

NAO GRAVA NADA NO BANCO. So le e escreve o JSON.

USO
  python gerar_json_baixas.py
  python gerar_json_baixas.py --seco    # mostra, nao grava
"""
import json
import sqlite3
import sys
from pathlib import Path

SECO = "--seco" in sys.argv
SAIDA = Path("telas") / "baixas.json"


def acha_db():
    try:
        import database as db
        for n in ("DB_PATH", "CAMINHO_DB", "db_path", "caminho_db", "ARQUIVO"):
            v = getattr(db, n, None)
            if isinstance(v, (str, Path)) and str(v).strip():
                p = Path(str(v))
                if p.is_file():
                    return p
    except Exception:
        pass
    for padrao in ("*.db", "*.sqlite", "*.sqlite3"):
        achados = sorted(Path(".").glob(padrao),
                         key=lambda p: p.stat().st_size, reverse=True)
        if achados:
            return achados[0]
    sys.exit("banco nao encontrado")


DB = acha_db()
con = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True, timeout=15)
try:
    cols = [r[1] for r in con.execute("PRAGMA table_info(reembolsos)")]
    tem_view = con.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='view' "
        "AND name='vw_reembolsos'").fetchone()[0] > 0
    exemplo = con.execute(
        "SELECT COUNT(*) FROM reembolsos WHERE baixa_em IS NOT NULL "
        "AND TRIM(baixa_em) <> ''").fetchone()[0] if "baixa_em" in cols else 0
finally:
    con.close()

if not cols:
    sys.exit("tabela reembolsos nao existe em %s" % DB)

BAIXA = [c for c in ("baixa_em", "baixa_protocolo", "baixa_obs") if c in cols]

print("=" * 70)
print("BANCO: %s" % DB)
print("=" * 70)
print("  colunas de baixa presentes: %s" % (", ".join(BAIXA) or "nenhuma"))
print("  view vw_reembolsos        : %s" % ("sim" if tem_view else "nao"))
print("  remessas ja baixadas      : %d" % exemplo)

# ---------------------------------------------------------------- montagem
colunas = ["numero_remessa", "status", "formato_guia", "score",
           "valor_reembolso_cliente", "data_vencimento", "motivo_incompleta"]
colunas = [c for c in colunas if c in cols]
colunas += [c for c in BAIXA if c not in colunas]

campos = [
    {"campo": "status", "rotulo": "Status", "tipo": "selecao",
     "opcoes": ["OK", "REVISAR", "INCOMPLETA"],
     "ajuda": "Resultado da conferencia da remessa."},
]
if "valor_reembolso_cliente" in cols:
    campos.append({"campo": "valor_reembolso_cliente",
                   "rotulo": "Valor do reembolso", "tipo": "numero",
                   "ajuda": "Aceita 28,47 e 28.47."})
if "motivo_incompleta" in cols:
    campos.append({"campo": "motivo_incompleta", "rotulo": "O que falta",
                   "tipo": "texto_longo", "max": 300})

if "baixa_em" in cols:
    # texto, nao data: campo de data no formulario sempre envia um valor e
    # impediria desfazer a baixa. Texto vazio grava NULL e desfaz.
    campos.append({"campo": "baixa_em", "rotulo": "Data da baixa",
                   "tipo": "texto",
                   "regex": r"^(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})$",
                   "ajuda": "DD/MM/AAAA. Deixe em branco para desfazer a baixa."})
if "baixa_protocolo" in cols:
    campos.append({"campo": "baixa_protocolo", "rotulo": "Protocolo",
                   "tipo": "texto", "max": 40,
                   "ajuda": "Numero do lancamento no sistema."})
if "baixa_obs" in cols:
    campos.append({"campo": "baixa_obs", "rotulo": "Observacao",
                   "tipo": "texto_longo", "max": 300})

filtros = [{"campo": "numero_remessa", "operador": "contem",
            "rotulo": "Remessa"}]
if "status" in cols:
    filtros.append({"campo": "status", "operador": "igual",
                    "rotulo": "Status"})
if tem_view:
    filtros.append({"campo": "baixa", "operador": "igual", "rotulo": "Baixa"})

regra = {
    "id": "baixas",
    "titulo": "Baixas e correcoes",
    "icone": "✅",
    "ordem": 30,
    "descricao": "Consulta por remessa, correcao de campos e baixa no sistema.",
    "chave": "numero_remessa",
    "fonte": {
        "sql": "SELECT * FROM %s ORDER BY numero_remessa"
               % ("vw_reembolsos" if tem_view else "reembolsos"),
        "limite": 1000,
    },
    "filtros": filtros,
    "colunas": colunas,
    "formulario": {"tabela": "reembolsos", "campos": campos},
}

texto = json.dumps(regra, ensure_ascii=False, indent=2) + "\n"

print()
print("  fonte.sql   : %s" % regra["fonte"]["sql"])
print("  colunas     : %s" % ", ".join(colunas))
print("  filtros     : %s" % ", ".join(f["campo"] for f in filtros))
print("  formulario  : %s" % ", ".join(c["campo"] for c in campos))

if SECO:
    print()
    print("--seco: nada gravado. Conteudo:")
    print(texto)
    raise SystemExit(0)

SAIDA.parent.mkdir(exist_ok=True)
SAIDA.write_text(texto, encoding="utf-8")
print()
print("gravado: %s (%d bytes)" % (SAIDA, len(texto)))

if not BAIXA:
    print()
    print("AVISO: sem colunas de baixa. Para incluir, rode primeiro:")
    print("  python migrar_baixa.py --aplicar")
    print("  python gerar_json_baixas.py")
elif not tem_view:
    print()
    print("AVISO: view vw_reembolsos ausente, entao a coluna calculada")
    print("'baixa' (SIM/NAO) nao aparece na tabela. Rode:")
    print("  python migrar_baixa.py --aplicar")
