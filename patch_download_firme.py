import ast, shutil, sys
from pathlib import Path

ALVO = Path("outlook_reader.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: outlook_reader.py nao encontrado.")
src = ALVO.read_text(encoding="utf-8-sig")
if "_COM_DOWNLOAD_FIRME" in src:
    sys.exit("ABORTADO: patch 4 ja aplicado.")

BLOCO = '''

# --- _COM_DOWNLOAD_FIRME ------------------------------------------------
# 1. Grava store_id ao listar, para GetItemFromID funcionar em mailbox
#    secundaria, PST ou caixa compartilhada. Sem isso a reabertura falha
#    e o objeto antigo volta a estourar 0x800401FD no download.
# 2. _salvar_anexos tenta de novo uma vez quando o objeto perde o
#    servidor, reabrindo a mensagem pelo EntryID + store.
# 3. Se nada for salvo e houve erro, levanta excecao em vez de devolver
#    lista vazia. O e-mail NAO e marcado como processado e fica livre
#    para a proxima coleta.
_COM_ORFAOS = {-2147220995, -2147221164, -2147023174}

_coletar_itens_antes_firme = _coletar_itens_pasta
_salvar_anexos_antes_firme = _salvar_anexos


def _com_codigo(exc):
    codigo = getattr(exc, "hresult", None)
    if codigo is None:
        args = getattr(exc, "args", ())
        if args and isinstance(args[0], int):
            codigo = args[0]
    return codigo


def _com_e_orfao(exc):
    return _com_codigo(exc) in _COM_ORFAOS


def _coletar_itens_pasta(pasta, corte, prefixo, vistos, resultados):  # noqa: F811
    antes = len(resultados)
    _coletar_itens_antes_firme(pasta, corte, prefixo, vistos, resultados)
    for email in resultados[antes:]:
        if "store_id" in email:
            continue
        try:
            email["store_id"] = email["item"].Parent.StoreID
        except Exception:
            email["store_id"] = None


def _com_reabrir(mensagem):
    """Reabre a mensagem depois que o objeto perdeu o servidor."""
    entry_id = None
    store_id = None
    try:
        entry_id = mensagem.EntryID
    except Exception:
        pass
    try:
        store_id = mensagem.Parent.StoreID
    except Exception:
        pass
    if not entry_id:
        return mensagem
    try:
        _resetar_outlook()
        ns = _obter_outlook().GetNamespace("MAPI")
        if store_id:
            try:
                return ns.GetItemFromID(entry_id, store_id)
            except Exception:
                pass
        return ns.GetItemFromID(entry_id)
    except Exception as e:
        log.warning("Nao foi possivel reabrir a mensagem: %s", e)
        return mensagem


def _salvar_anexos(mensagem, destino):  # noqa: F811
    """Salva anexos; recupera de objeto orfao; falha alto se nada salvar."""
    salvos = []
    ultimo_erro = None
    for tentativa in (1, 2):
        salvos = []
        try:
            anexos = mensagem.Attachments
            total = anexos.Count
        except Exception as e:
            ultimo_erro = e
            log.warning("Sem acesso aos anexos: %s", e)
            if tentativa == 1 and _com_e_orfao(e):
                mensagem = _com_reabrir(mensagem)
                continue
            raise
        for i in range(1, total + 1):
            try:
                anexo = anexos.Item(i)
                nome = anexo.FileName
                if not nome:
                    continue
                caminho = destino / nome
                if caminho.exists():
                    stem, suf = caminho.stem, caminho.suffix
                    n = 1
                    while caminho.exists():
                        caminho = destino / f"{stem}_{n}{suf}"
                        n += 1
                anexo.SaveAsFile(str(caminho))
                salvos.append(caminho)
            except Exception as e:
                ultimo_erro = e
                log.warning("Anexo %d nao salvo: %s", i, e)
                if tentativa == 1 and not salvos and _com_e_orfao(e):
                    break
        if salvos:
            return salvos
        if tentativa == 1 and ultimo_erro is not None and _com_e_orfao(ultimo_erro):
            mensagem = _com_reabrir(mensagem)
            continue
        break
    if not salvos and ultimo_erro is not None:
        raise ultimo_erro
    return salvos
'''

novo = src.rstrip() + "\n" + BLOCO
ast.parse(novo)
shutil.copy2(ALVO, "outlook_reader_antes_download_firme.bak")
ALVO.write_text(novo, encoding="utf-8")
print("PATCH 4 APLICADO em outlook_reader.py")
print("backup: outlook_reader_antes_download_firme.bak")
