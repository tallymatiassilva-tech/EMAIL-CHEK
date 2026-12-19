import ast, shutil, sys
from pathlib import Path

ALVO = Path("outlook_reader.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: outlook_reader.py nao encontrado.")
src = ALVO.read_text(encoding="utf-8-sig")
if "_COM_ITEM_FRESCO" in src:
    sys.exit("ABORTADO: patch 3 ja aplicado.")

BLOCO = '''

# --- _COM_ITEM_FRESCO ----------------------------------------------------
# O download quebrava com 0x800401FD (objeto nao conectado ao servidor)
# porque a lista guardava o objeto COM da mensagem em "item". Esse objeto
# fica preso ao Outlook que o listou: quando a conexao e reciclada, ou
# quando a lista atravessa outra interacao do Streamlit, ele perde o
# servidor por tras e estoura no primeiro acesso a Attachments.
# Agora o download reabre a mensagem pelo EntryID na hora de salvar, e as
# listas devolvem apenas dados serializaveis.
_COM_ITEM_FRESCO = True

_processar_email_antes_id = processar_email
_listar_reembolso_antes_id = listar_emails_reembolso
_listar_recursivo_antes_id = listar_emails_recursivo


def _com_item_por_id(entry_id, store_id=None, fallback=None):
    """Reabre a mensagem pelo EntryID. Usa fallback se nao conseguir."""
    if not entry_id:
        return fallback
    try:
        ns = _obter_outlook().GetNamespace("MAPI")
    except Exception as e:
        log.warning("Sem sessao do Outlook para reabrir item: %s", e)
        return fallback
    tentativas = []
    if store_id:
        tentativas.append((entry_id, store_id))
    tentativas.append((entry_id,))
    for args in tentativas:
        try:
            return ns.GetItemFromID(*args)
        except Exception:
            continue
    log.warning("Item %s nao relocalizado; usando objeto antigo", str(entry_id)[:24])
    return fallback


def _com_sem_objeto(lista):
    """Tira o COM das listas: so dados serializaveis seguem adiante."""
    if not isinstance(lista, list):
        return lista
    saida = []
    for email in lista:
        if isinstance(email, dict):
            email = dict(email)
            email.pop("item", None)
        saida.append(email)
    return saida


def listar_emails_reembolso(*args, **kwargs):  # noqa: F811
    return _com_sem_objeto(_listar_reembolso_antes_id(*args, **kwargs))


def listar_emails_recursivo(*args, **kwargs):  # noqa: F811
    return _com_sem_objeto(_listar_recursivo_antes_id(*args, **kwargs))


def processar_email(email, pasta_destino, ordem=0):  # noqa: F811
    item = _com_item_por_id(
        email.get("entry_id"),
        email.get("store_id"),
        email.get("item"),
    )
    if item is None:
        log.warning(
            "E-mail %s sem mensagem localizavel — nao baixado",
            str(email.get("entry_id"))[:24],
        )
        return {
            "remessa": email.get("remessa"),
            "anexos": [],
            "pulado": False,
            "sem_anexo": True,
        }
    atualizado = dict(email)
    atualizado["item"] = item
    return _processar_email_antes_id(atualizado, pasta_destino, ordem)
'''

novo = src.rstrip() + "\n" + BLOCO
ast.parse(novo)
shutil.copy2(ALVO, "outlook_reader_antes_item_fresco.bak")
ALVO.write_text(novo, encoding="utf-8")
print("PATCH 3 APLICADO em outlook_reader.py")
print("backup: outlook_reader_antes_item_fresco.bak")
