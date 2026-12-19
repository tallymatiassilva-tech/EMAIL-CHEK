"""Teste de fumaca das dependencias do app, sem abrir o Streamlit.

Verifica o que o app importa e o que deixaria de funcionar. Leitura apenas.

RESPONDE
    1. cada modulo que o app precisa existe e importa?
    2. cada funcao/atributo usado pelo app existe no modulo?
    3. a assinatura de processar_pasta_raiz aceita as tres formas de chamada?
    4. o app e o coletar.py falam a mesma lingua?
"""
import importlib
import inspect
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# modulo -> atributos que o app usa
NECESSARIOS = {
    "database": ["init_db", "cursor", "buscar_por_remessa", "upsert_reembolso",
                 "email_ja_processado", "listar"],
    "persistence": ["estatisticas_por_status", "estatisticas_por_camada",
                    "historico_recente", "salvar_resultado", "init_historico"],
    "pipeline": ["processar_pasta_raiz", "processar_remessa", "listar_pendencias",
                 "detalhar_remessa", "aplicar_correcoes", "reprocessar",
                 "listar_incompletas", "contar_pendencias"],
    "conciliation_engine": ["conciliar", "conciliar_remessa"],
    "export_excel": ["exportar"],
    "dashboard": ["mostrar_dashboard"],
    "backup": ["criar_backup", "listar_backups"],
    "resolver_revisao": ["listar_em_revisao", "aplicar_decisao"],
    "document_classifier": ["classificar"],
    "pdf_reader": ["extrair_por_tipo"],
    # o app importa estas; se faltar, a pagina correspondente morre
    "outlook_reader": ["OutlookIndisponivel", "coletar_todos",
                       "listar_emails_recursivo", "listar_emails_reembolso",
                       "listar_pastas", "validar_pasta_destino"],
    "ver_fila": ["_carregar", "_resumo", "_formatar"],
    "ver_layouts": ["_carregar", "_resumo", "_formatar"],
    "resolver_fila": ["_resumo_entrada", "_aplicar"],
}

print("=" * 76)
print("1. MODULOS E ATRIBUTOS")
print("=" * 76)

faltando_total = 0
for modulo, attrs in NECESSARIOS.items():
    try:
        mod = importlib.import_module(modulo)
    except Exception as e:
        print("  %-22s AUSENTE  (%s: %s)"
              % (modulo, type(e).__name__, str(e)[:40]))
        faltando_total += len(attrs)
        continue
    faltando = [a for a in attrs if not hasattr(mod, a)]
    if faltando:
        print("  %-22s OK, mas falta: %s" % (modulo, ", ".join(faltando)))
        faltando_total += len(faltando)
    else:
        print("  %-22s OK (%d atributos)" % (modulo, len(attrs)))

print()
print("  total de atributos ausentes: %d" % faltando_total)

print()
print("=" * 76)
print("2. ASSINATURA DE processar_pasta_raiz")
print("=" * 76)
try:
    import pipeline
    sig = inspect.signature(pipeline.processar_pasta_raiz)
    print("  %s" % sig)
    for chamada, ok in [
        ("(raiz)", {"raiz": "."}),
        ("(raiz, remessas=[...])", {"raiz": ".", "remessas": []}),
        ("(raiz, apenas_novas=True)", {"raiz": ".", "apenas_novas": True}),
    ]:
        try:
            sig.bind(**ok)
            print("  %-30s aceita" % chamada)
        except TypeError as e:
            print("  %-30s REJEITA (%s)" % (chamada, e))
except Exception as e:
    print("  nao foi possivel inspecionar: %s" % e)

print()
print("=" * 76)
print("3. O APP E O COLETAR.py FALAM A MESMA LINGUA?")
print("=" * 76)
esperado_pelo_app = {"coletar_todos", "listar_emails_recursivo",
                     "listar_emails_reembolso", "listar_pastas",
                     "validar_pasta_destino", "OutlookIndisponivel"}
try:
    import coletar
    tem = {n for n in dir(coletar) if not n.startswith("__")}
    print("  coletar.py expoe: %s" % ", ".join(sorted(tem)))
    print()
    print("  que o app espera de outlook_reader: %d funcoes" % len(esperado_pelo_app))
    ausentes = esperado_pelo_app - tem
    print("  dessas, coletar.py tambem tem: %d" % len(esperado_pelo_app & tem))
    print("  ausentes em coletar.py: %s" % (", ".join(sorted(ausentes)) or "nenhuma"))
except Exception as e:
    print("  coletar.py nao importou: %s" % e)

print()
print("=" * 76)
print("4. STATUS USADOS PELO APP")
print("=" * 76)
try:
    from config import Status
    for nome in ("INCOMPLETA", "REVISAO", "DIV_CNPJ", "DIV_NF", "DIV_VALOR",
                 "DIV_DATA", "AGUARDANDO", "CONFERIDO", "DUPLICADO",
                 "AGRUPADO", "AGRUPADO_CONF"):
        print("  Status.%-14s %s" % (nome, "existe" if hasattr(Status, nome) else "AUSENTE"))
except Exception as e:
    print("  config nao importou: %s" % e)

print()
print("=" * 76)
print("5. VEREDITO")
print("=" * 76)
if faltando_total == 0:
    print("  Todas as dependencias do app resolvem. O app deve subir.")
else:
    print("  %d referencia(s) quebrada(s). As paginas que usam cada uma" % faltando_total)
    print("  vao mostrar erro em vez de funcionar. Veja a lista do bloco 1.")
print()
print("fim. nada foi alterado.")
