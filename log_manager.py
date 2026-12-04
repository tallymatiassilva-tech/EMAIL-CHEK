"""Logging rotativo por dia + log por remessa.

CORREÇÃO APLICADA NESTA VERSÃO (rotação travada no Windows):

O RotatingFileHandler padrão tenta renomear o arquivo de log quando ele
atinge o tamanho máximo. No Windows, os.rename falha com PermissionError
[WinError 32] quando outro processo mantém o arquivo aberto — o que
acontece sempre que o app Streamlit está rodando enquanto o pipeline ou
um script de teste grava log.

O erro não derrubava o programa, mas poluía a saída com um traceback
inteiro a cada linha de log, e o registro daquela linha se perdia.

Agora o handler usa uma subclasse tolerante: se a rotação falhar por
arquivo em uso, ela é adiada e o handler continua escrevendo no arquivo
atual. O log cresce além do limite até o app ser fechado, e a rotação
acontece na execução seguinte.

Também foram adicionados dois parâmetros ao handler:
- delay=True: o arquivo só é aberto na hora de escrever, em vez de ficar
  aberto desde a criação do handler. Isso reduz a janela de conflito.
- errors="replace": um caractere inválido no log não derruba o handler.

O StreamHandler (saída no console) não foi alterado.
"""

import logging
from datetime import datetime
from logging.handlers import RotatingFileHandler

from config import LOGS_DIR


class _RotatingFileHandlerSeguro(RotatingFileHandler):
    """RotatingFileHandler tolerante a arquivo aberto por outro processo.

    No Windows, os.rename falha com PermissionError quando outro processo
    (o app Streamlit, por exemplo) mantém o arquivo de log aberto. O
    handler padrão deixa a exceção subir e o registro se perde.

    Aqui a rotação é tentada, e se falhar o handler continua escrevendo
    no arquivo atual. O log cresce além do limite, mas nada se perde.
    """

    def doRollover(self):
        try:
            super().doRollover()
        except PermissionError:
            # Outro processo segura o arquivo. Segue escrevendo no atual.
            # A rotação será tentada de novo na próxima vez que o limite
            # for atingido — provavelmente com o app já fechado.
            pass
        except OSError:
            # Qualquer outra falha de sistema de arquivos: idem.
            pass


def get_logger(nome: str = "reembolsos") -> logging.Logger:
    logger = logging.getLogger(nome)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    arquivo = LOGS_DIR / f"{datetime.now():%Y_%m_%d}.log"
    fh = _RotatingFileHandlerSeguro(
        arquivo,
        maxBytes=10_000_000,
        backupCount=10,
        encoding="utf-8",
        delay=True,
        errors="replace",
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)
    return logger


def log_remessa(numero_remessa: str, mensagem: str, nivel: str = "info"):
    """Grava linha no Log.txt da pasta da remessa."""
    from config import REEMBOLSOS_DIR

    pasta = next(REEMBOLSOS_DIR.rglob(numero_remessa), None)
    if not pasta:
        return
    try:
        with open(pasta / "Log.txt", "a", encoding="utf-8") as f:
            f.write(
                f"{datetime.now():%Y-%m-%d %H:%M:%S} | {nivel.upper()} | {mensagem}\n"
            )
    except OSError:
        # O log por remessa nunca deve derrubar o pipeline
        pass
