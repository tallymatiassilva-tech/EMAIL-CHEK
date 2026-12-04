"""Leitura de e-mails do Outlook e download de anexos.

SOMENTE LEITURA: nunca move, marca, exclui ou altera nada no Outlook.
A pasta de origem e a pasta de destino dos anexos sao escolhidas na tela.

REGRA CENTRAL DESTE MODULO
Nenhum objeto COM do Outlook atravessa a fronteira daqui para fora. As
funcoes publicas devolvem apenas texto, numero e booleano.

O motivo e o bug que este desenho resolve:

O Streamlit executa o script em uma thread nova a cada interacao, e
guarda os valores em st.session_state. Um objeto COM guardado ali nasce
na thread A e e usado na thread B, e o servidor por tras dele ja nao
existe:

    0x800401FD  (-2147220995)  objeto nao conectado ao servidor
    0xC0000005  (-1073741819)  falha de acesso a memoria, mata o processo

Por isso o download reabre a mensagem pelo EntryID dentro da mesma
chamada, na mesma thread, em vez de reaproveitar o objeto da listagem.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import win32com.client

from config import (
    EMAIL_MAX_AGE_DAYS,
    PASTA_ANEXOS_PADRAO,
    PASTA_OUTLOOK_PADRAO,
    REGEX_REMESSA,
)
from database import email_ja_processado, registrar_email
from log_manager import get_logger

log = get_logger("outlook")

RE_REMESSA = re.compile(REGEX_REMESSA, re.IGNORECASE)

CLASSE_EMAIL = 43
NIVEL_MAXIMO = 10


class OutlookIndisponivel(Exception):
    """Outlook não está aberto ou não pôde ser acessado."""


# ---------------------------------------------------------------------------
# SESSAO COM
# ---------------------------------------------------------------------------
def _com_iniciar() -> None:
    """Inicializa o COM nesta thread. Idempotente e barato.

    O pywin32 exige CoInitialize por thread. O main.py roda na thread
    principal, mas o Streamlit usa threads diferentes a cada interacao.
    """
    try:
        import pythoncom

        pythoncom.CoInitialize()
    except Exception:
        # Ja inicializado nesta thread, ou pythoncom indisponivel.
        pass


def _conectar():
    """Abre uma sessao MAPI nova e devolve o namespace."""
    _com_iniciar()
    try:
        app = win32com.client.Dispatch("Outlook.Application")
        return app.GetNamespace("MAPI")
    except Exception as e:
        raise OutlookIndisponivel(f"Não foi possível conectar ao Outlook: {e}") from e


def _obter_outlook():
    """Compatibilidade: devolve o aplicativo do Outlook, sem cache.

    Cada chamada abre uma conexao nova. Guardar o objeto em atributo de
    funcao vazava COM de uma thread para outra.
    """
    _com_iniciar()
    return win32com.client.Dispatch("Outlook.Application")


def _resetar_outlook():
    """Compatibilidade: nao existe conexao guardada para descartar."""
    return None


def _store_id(item):
    """StoreID da pasta dona do item. None quando nao da para ler."""
    try:
        return item.Parent.StoreID
    except Exception:
        return None


def _item_por_id(ns, entry_id, store_id=None, antigo=None):
    """Reabre a mensagem pelo EntryID, dentro da sessao atual."""
    if entry_id:
        tentativas = []
        if store_id:
            tentativas.append((entry_id, store_id))
        tentativas.append((entry_id,))
        for args in tentativas:
            try:
                return ns.GetItemFromID(*args)
            except Exception:
                continue
        log.warning("Item %s nao relocalizado pelo EntryID", str(entry_id)[:24])
    if antigo is not None:
        return antigo
    raise OutlookIndisponivel(
        "Mensagem nao localizada no Outlook. Leia a pasta novamente."
    )


# ---------------------------------------------------------------------------
# SELECAO DE PASTA DE LEITURA
# ---------------------------------------------------------------------------
def _contar_itens(pasta) -> int:
    """Conta itens com fallback. Retorna -1 quando desconhecido.

    Em modo Exchange em cache, Items.Count devolve 0 para pasta cujo
    conteudo ainda nao foi baixado. Nesse caso 0 NAO significa vazia, e
    por isso nenhuma decisao do sistema deve depender deste numero.
    """
    try:
        n = pasta.Items.Count
        if isinstance(n, int):
            return n
        log.debug("Items.Count nao retornou int: %r", type(n))
    except Exception as e:
        log.debug("Falha em Items.Count de %r: %s", pasta, e)
    try:
        n = pasta.Folder.Items.Count
        if isinstance(n, int):
            return n
    except Exception as e:
        log.debug("Falha em Folder.Items.Count de %r: %s", pasta, e)
    return -1


def listar_pastas() -> list[dict]:
    """Lista TODAS as pastas de e-mail do Outlook, recursivamente.

    Retorna lista de dicts com: nome, caminho, total_itens, nivel.
    total_itens = -1 quando a contagem não pôde ser obtida.
    Nenhuma pasta é filtrada: o usuário decide qual ler.
    """
    ns = _conectar()
    pastas = []

    def _percorrer(pasta, caminho="", nivel=0):
        if nivel > NIVEL_MAXIMO:
            return
        try:
            nome = pasta.Name
            caminho_atual = f"{caminho}/{nome}" if caminho else nome
            pastas.append(
                {
                    "nome": nome,
                    "caminho": caminho_atual,
                    "total_itens": _contar_itens(pasta),
                    "nivel": nivel,
                }
            )
            for sub in pasta.Folders:
                _percorrer(sub, caminho_atual, nivel + 1)
        except Exception as e:
            log.debug("Falha ao percorrer pasta: %s", e)

    for store in ns.Folders:
        try:
            _percorrer(store)
        except Exception:
            continue

    log.info("Listadas %d pastas do Outlook", len(pastas))
    return pastas


def escolher_pasta(pastas: list[dict], termo: str | None = None) -> dict | None:
    """Filtra pastas por termo e retorna a melhor correspondência."""
    termo = (termo or PASTA_OUTLOOK_PADRAO).strip().upper()

    exatas = [p for p in pastas if p["nome"].strip().upper() == termo]
    if len(exatas) == 1:
        return exatas[0]
    if len(exatas) > 1:
        # Nao desempatar por total_itens: o Outlook devolve 0 em pasta
        # nao sincronizada, e o criterio escolhia a pasta errada.
        exatas.sort(key=lambda p: (p["nivel"], p["caminho"]))
        return exatas[0]

    candidatas = [p for p in pastas if termo in p["nome"].upper()]
    if not candidatas:
        candidatas = [p for p in pastas if termo in p["caminho"].upper()]

    if len(candidatas) == 1:
        return candidatas[0]
    if len(candidatas) > 1:
        candidatas.sort(key=lambda p: (p["nivel"], p["caminho"]))
        return candidatas[0]
    return None


def _localizar_pasta_por_caminho(ns, caminho: str):
    """Localiza uma pasta pelo caminho completo 'Caixa/Sub/SubSub'."""
    partes = [p for p in caminho.split("/") if p]
    if not partes:
        return None

    def _buscar(pasta, restante):
        if not restante:
            return pasta
        alvo = restante[0].strip().upper()
        try:
            for sub in pasta.Folders:
                if sub.Name.strip().upper() == alvo:
                    return _buscar(sub, restante[1:])
        except Exception:
            pass
        return None

    for store in ns.Folders:
        if store.Name.strip().upper() == partes[0].strip().upper():
            return _buscar(store, partes[1:])
        try:
            for pasta in store.Folders:
                if pasta.Name.strip().upper() == partes[0].strip().upper():
                    return _buscar(pasta, partes[1:])
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# DESTINO DOS ANEXOS
# ---------------------------------------------------------------------------
def validar_pasta_destino(caminho: str | Path) -> Path:
    """Valida e cria a pasta de destino dos anexos.

    Aceita caminho absoluto ou relativo ao projeto.
    Levanta ValueError se o caminho for inválido ou não puder ser criado.
    """
    p = Path(caminho).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        raise ValueError(f"Não foi possível criar a pasta de destino '{p}': {e}") from e

    if not p.is_dir():
        raise ValueError(f"O caminho '{p}' existe mas não é uma pasta")

    teste = p / ".escrita_ok"
    try:
        teste.write_text("ok", encoding="utf-8")
        teste.unlink()
    except Exception as e:
        raise ValueError(f"A pasta '{p}' não permite escrita: {e}") from e
    return p


def _pasta_remessa(numero_remessa: str, pasta_destino: Path) -> Path:
    """Cria a subpasta da remessa dentro do destino escolhido."""
    pasta = pasta_destino / numero_remessa
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


# ---------------------------------------------------------------------------
# LISTAGEM (SOMENTE LEITURA)
# ---------------------------------------------------------------------------
def _extrair_remessa(assunto: str) -> str | None:
    if not assunto:
        return None
    m = RE_REMESSA.search(assunto)
    return m.group(1) if m else None


def _contar_anexos_item(item) -> int:
    """Quantos anexos o item tem. 0 quando nao da para ler.

    Contado aqui, com o item vivo, dentro da mesma chamada. Assim a tela
    nao precisa abrir o item depois - que e o que quebrava.
    """
    try:
        return int(item.Attachments.Count)
    except Exception as e:
        log.debug("Falha ao contar anexos: %s", e)
        return 0


def _colher_itens(pasta, corte, prefixo: str, vistos: set, resultados: list):
    """Varre uma pasta e suas subpastas, acumulando e-mails de reembolso.

    Guarda apenas dados serializaveis. Nenhum objeto COM vai para a
    lista - e isso que permite a lista sobreviver ao session_state.
    """
    itens = None
    ordenada = False
    try:
        itens = pasta.Items
        itens.Sort("[ReceivedTime]", True)
        ordenada = True
    except Exception as e:
        log.warning("Falha ao ordenar '%s': %s", prefixo, e)

    if itens is not None:
        try:
            for item in itens:
                try:
                    if getattr(item, "Class", None) != CLASSE_EMAIL:
                        continue

                    data = item.ReceivedTime
                    if data is not None:
                        data = data.replace(tzinfo=None)
                        if data < corte:
                            # Ordenado do mais novo para o mais antigo: o
                            # que vem depois tambem esta fora do periodo.
                            # Sem isso a leitura percorria a pasta inteira.
                            if ordenada:
                                break
                            continue

                    assunto = item.Subject or ""
                    remessa = _extrair_remessa(assunto)
                    if not remessa:
                        continue

                    eid = item.EntryID
                    if not eid or eid in vistos:
                        continue
                    vistos.add(eid)

                    resultados.append(
                        {
                            "entry_id": eid,
                            "store_id": _store_id(item),
                            "assunto": assunto,
                            "remetente": item.SenderName or "",
                            "data_email": data.isoformat(timespec="seconds")
                            if data
                            else None,
                            "remessa": remessa,
                            "pasta_origem": prefixo,
                            "anexos": _contar_anexos_item(item),
                        }
                    )
                except Exception as e:
                    log.warning("Erro ao ler item: %s", e)
                    continue
        except Exception as e:
            log.warning("Erro ao iterar pasta '%s': %s", prefixo, e)

    try:
        subpastas = list(pasta.Folders)
    except Exception:
        subpastas = []

    for sub in subpastas:
        try:
            nome_sub = sub.Name
        except Exception:
            continue
        _colher_itens(sub, corte, f"{prefixo}/{nome_sub}", vistos, resultados)


def _listar(caminho_pasta: str, dias: int | None, rotulo: str) -> list[dict]:
    """Base comum das duas funcoes de listagem."""
    dias = dias or EMAIL_MAX_AGE_DAYS
    ns = _conectar()
    raiz = _localizar_pasta_por_caminho(ns, caminho_pasta)
    if not raiz:
        log.warning("Pasta '%s' não encontrada no Outlook", caminho_pasta)
        return []

    corte = datetime.now() - timedelta(days=dias)
    resultados = []
    vistos = set()
    _colher_itens(raiz, corte, caminho_pasta, vistos, resultados)

    log.info(
        "Encontrados %d e-mails de reembolso em '%s'%s",
        len(resultados),
        caminho_pasta,
        rotulo,
    )
    return resultados


def listar_emails_reembolso(caminho_pasta: str, dias: int | None = None) -> list[dict]:
    """Lista e-mails de reembolso da pasta escolhida (somente leitura)."""
    return _listar(caminho_pasta, dias, "")


def listar_emails_recursivo(caminho_pasta: str, dias: int | None = None) -> list[dict]:
    """Lista e-mails de reembolso da pasta escolhida E das subpastas."""
    return _listar(caminho_pasta, dias, " (recursivo)")


# ---------------------------------------------------------------------------
# DOWNLOAD
# ---------------------------------------------------------------------------
def _salvar_anexos(mensagem, destino: Path) -> list[Path]:
    """Salva anexos em disco. Não altera nada no e-mail.

    Se houver anexo e nenhum puder ser salvo, a excecao sobe. O chamador
    precisa saber, para nao marcar o e-mail como processado e queimar o
    documento para sempre.
    """
    salvos = []
    falhas = []

    anexos = mensagem.Attachments
    total = anexos.Count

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
            falhas.append(e)
            log.warning("Anexo %d nao salvo: %s", i, e)

    if not salvos and falhas:
        raise falhas[0]
    return salvos


def processar_email(
    email: dict,
    pasta_destino: Path,
    ordem: int = 0,
    ns=None,
) -> dict:
    """Baixa anexos de um e-mail para a pasta escolhida. Não altera o e-mail.

    Reabre a mensagem pelo EntryID na sessao atual. Nao depende de objeto
    COM guardado de outra execucao.
    """
    entry_id = email.get("entry_id")
    remessa = email.get("remessa")
    if not entry_id or not remessa:
        raise ValueError("E-mail sem entry_id ou sem remessa")

    if email_ja_processado(entry_id):
        log.info("E-mail %s já processado, ignorado", entry_id[:20])
        return {
            "remessa": remessa,
            "anexos": [],
            "pulado": True,
            "sem_anexo": False,
        }

    sessao = ns if ns is not None else _conectar()
    mensagem = _item_por_id(sessao, entry_id, email.get("store_id"), email.get("item"))

    destino = _pasta_remessa(remessa, pasta_destino)
    anexos = _salvar_anexos(mensagem, destino)

    # E-mail sem anexo salvo NAO entra em email_processado. Antes o
    # registrar_email rodava incondicionalmente: um anexo corrompido ou
    # filtrado por extensao queimava o e-mail para sempre, e a remessa
    # aparecia na tela como coletada com zero anexos.
    if not anexos:
        log.warning(
            "E-mail %s: nenhum anexo salvo — nao marcado como processado",
            entry_id[:20],
        )
        return {
            "remessa": remessa,
            "anexos": [],
            "pulado": False,
            "sem_anexo": True,
        }

    registrar_email(
        entry_id=entry_id,
        numero_remessa=remessa,
        assunto=email["assunto"],
        remetente=email["remetente"],
        data_email=email["data_email"],
        ordem=ordem,
    )

    log.info("Remessa %s: %d anexos salvos em %s", remessa, len(anexos), destino)
    return {
        "remessa": remessa,
        "anexos": anexos,
        "pulado": False,
        "sem_anexo": False,
    }


def coletar_todos(
    caminho_pasta: str,
    pasta_destino: str | Path | None = None,
    dias: int | None = None,
    recursivo: bool = False,
) -> dict:
    """Coleta completa: lê a pasta escolhida e salva anexos no destino.

    caminho_pasta: caminho do Outlook retornado por listar_pastas()['caminho'].
    pasta_destino: onde salvar os anexos. Se None, usa PASTA_ANEXOS_PADRAO.
    recursivo: quando True, varre a pasta e todas as subpastas.
    """
    try:
        destino = validar_pasta_destino(pasta_destino or PASTA_ANEXOS_PADRAO)
    except ValueError as e:
        log.error("%s", e)
        return {"ok": False, "erro": str(e), "remessas": {}}

    try:
        if recursivo:
            emails = listar_emails_recursivo(caminho_pasta, dias)
        else:
            emails = listar_emails_reembolso(caminho_pasta, dias)
    except OutlookIndisponivel as e:
        log.error("%s", e)
        return {"ok": False, "erro": str(e), "remessas": {}}

    total_pulados = 0
    total_processados = 0
    total_sem_anexo = 0
    erros = []
    remessas = {}

    # Uma sessao para o lote inteiro. Se ela morrer no meio (Outlook
    # reiniciou), o e-mail e tentado de novo com sessao nova.
    try:
        ns = _conectar()
    except OutlookIndisponivel as e:
        log.error("%s", e)
        return {"ok": False, "erro": str(e), "remessas": {}}

    for ordem, email in enumerate(emails):
        entry_id = str(email.get("entry_id", ""))[:20]
        try:
            r = processar_email(email, destino, ordem, ns=ns)
        except Exception as e:
            log.warning("Erro ao processar e-mail %s: %s", entry_id, e)
            try:
                ns = _conectar()
                r = processar_email(email, destino, ordem, ns=ns)
            except Exception as e2:
                log.warning("Nova tentativa falhou em %s: %s", entry_id, e2)
                erros.append({"entry_id": entry_id, "erro": str(e2)})
                continue

        if r.get("pulado"):
            total_pulados += 1
        elif r.get("sem_anexo"):
            total_sem_anexo += 1
        else:
            total_processados += 1

        rem = r["remessa"]
        registro = remessas.setdefault(
            rem,
            {"anexos": [], "pulado": True, "sem_anexo": False},
        )
        registro["anexos"].extend(r.get("anexos") or [])
        if r.get("anexos"):
            registro["pulado"] = False
            registro["sem_anexo"] = False
        elif r.get("sem_anexo"):
            registro["sem_anexo"] = True

    log.info(
        "Coleta em %s: %d listado(s) | %d novo(s) | %d ja processado(s) "
        "| %d sem anexo | %d erro(s)",
        caminho_pasta,
        len(emails),
        total_processados,
        total_pulados,
        total_sem_anexo,
        len(erros),
    )

    return {
        "ok": True,
        "pasta_origem": caminho_pasta,
        "pasta_destino": str(destino),
        "remessas": remessas,
        "total_emails": len(emails),
        "total_processados": total_processados,
        "total_pulados": total_pulados,
        "total_sem_anexo": total_sem_anexo,
        "erros": erros,
        "recursivo": recursivo,
    }
