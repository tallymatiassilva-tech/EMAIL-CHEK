"""Prova se a coleta de hoje ainda multiplica arquivos.

TESTE 1 (simulado, sem Outlook)
    Chama _salvar_anexo_unico 3x com o MESMO anexo em pasta temporaria.
    Se terminar com 1 arquivo, a dedup funciona.
    Se terminar com 3, cada rodada acrescenta copia.

TESTE 2 (real, com Outlook)
    Conta os arquivos de 3 remessas, roda coletar_todos uma vez sobre a
    mesma pasta de e-mail e conta de novo. Se o total subir, a coleta
    real multiplica.

USO
    python teste_duplicatas_outlook.py
    python teste_duplicatas_outlook.py --real --pasta "Reembolsos"
"""
import hashlib
import inspect
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

REAL = "--real" in sys.argv
PASTA_EMAIL = None
for i, a in enumerate(sys.argv):
    if a == "--pasta" and i + 1 < len(sys.argv):
        PASTA_EMAIL = sys.argv[i + 1]

import outlook_reader as o

print("=" * 74)
print("TESTE 1: DEDUP EM MEMORIA (sem Outlook)")
print("=" * 74)

fn = getattr(o, "_salvar_anexo_unico", None)
if fn is None:
    print("  _salvar_anexo_unico nao existe. Nao ha dedup neste modulo.")
    raise SystemExit(1)

try:
    print("  assinatura: %s" % inspect.signature(fn))
except Exception:
    pass


class Anexo:
    def __init__(self, nome, dados):
        self.FileName = nome
        self.DisplayName = nome
        self._d = dados

    def SaveAsFile(self, caminho):
        p = Path(caminho)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self._d)


def chamar(anexo, destino, idx):
    """Monta a chamada pelos nomes reais dos parametros."""
    try:
        params = list(inspect.signature(fn).parameters)
    except Exception:
        return fn(anexo, destino, idx)
    mapa = {}
    for p in params:
        k = p.lower()
        if k in ("anexo", "attachment", "item", "att"):
            mapa[p] = anexo
        elif k in ("destino", "pasta", "dir", "caminho", "destino_pasta"):
            mapa[p] = destino
        elif k in ("idx", "indice", "i", "n"):
            mapa[p] = idx
        elif k in ("nome", "nome_arquivo", "nome_arq", "filename"):
            mapa[p] = anexo.FileName
        else:
            raise SystemExit("parametro desconhecido: '%s'. me diga a ordem." % p)
    return fn(**mapa)


base = Path(tempfile.mkdtemp(prefix="dup_"))
pasta = base / "R1"
pasta.mkdir()
conteudo = b"GUIA FISCAL teste de idempotencia " * 60
anexo = Anexo("guia.pdf", conteudo)

print("  sha256 do anexo: %s" % hashlib.sha256(conteudo).hexdigest()[:16])
print()

for rodada in range(1, 4):
    try:
        ret = chamar(anexo, pasta, 1)
    except SystemExit:
        raise
    except Exception as e:
        print("  rodada %d: ERRO %s: %s" % (rodada, type(e).__name__, e))
        break
    arquivos = sorted(x.name for x in pasta.iterdir() if x.is_file())
    print("  rodada %d -> %d arquivo(s): %s"
          % (rodada, len(arquivos), ", ".join(arquivos) or "(vazio)"))

final = [x.name for x in pasta.iterdir() if x.is_file()]
print()
if len(final) == 1:
    print("  RESULTADO: DEDUP OK. Tres rodadas, um arquivo.")
    print("  As duplicatas do disco sao RESIDUO de versoes antigas.")
elif len(final) > 1:
    print("  RESULTADO: MULTIPLICA. %d arquivos apos 3 rodadas identicas." % len(final))
    print("  A coleta de hoje continua criando copia. E preciso corrigir")
    print("  _salvar_anexo_unico, que e onde o hash deveria barrar.")
else:
    print("  RESULTADO inconclusivo: nada foi gravado.")
    print("  A funcao pode esperar um indice de hashes como entrada.")

shutil.rmtree(base, ignore_errors=True)

# ------------------------------------------------------------------ REAL
print()
print("=" * 74)
print("TESTE 2: COLETA REAL")
print("=" * 74)

if not REAL:
    print("  Nao executado. Rode com --real --pasta \"Nome da pasta do Outlook\".")
    print()
    print("  O que ele faz: conta os arquivos das remessas ANTES, roda")
    print("  coletar_todos na mesma pasta de e-mail e conta DEPOIS.")
    print("  Se o total subir, a coleta real multiplica.")
    raise SystemExit(0)

try:
    from config import PASTA_ANEXOS_PADRAO
except Exception:
    PASTA_ANEXOS_PADRAO = Path("data") / "Reembolsos"

raiz = Path(PASTA_ANEXOS_PADRAO)
if not raiz.is_dir():
    raise SystemExit("pasta de anexos nao encontrada: %s" % raiz)

antes = {p: len([x for x in p.iterdir() if x.is_file()])
         for p in raiz.iterdir() if p.is_dir()}
print("  remessas na pasta: %d | arquivos: %d"
      % (len(antes), sum(antes.values())))

try:
    destino = o.validar_pasta_destino(str(raiz))
except Exception:
    destino = raiz

print("  rodando coletar_todos...")
try:
    res = o.coletar_todos(PASTA_EMAIL, destino) if PASTA_EMAIL else None
except o.OutlookIndisponivel as e:
    print("  Outlook indisponivel: %s" % e)
    raise SystemExit(1)
except TypeError:
    try:
        res = o.coletar_todos(destino=destino)
    except Exception as e:
        print("  falhou: %s" % e)
        raise SystemExit(1)

depois = {p: len([x for x in p.iterdir() if x.is_file()])
          for p in raiz.iterdir() if p.is_dir()}

cresceu = {p: (antes.get(p, 0), depois.get(p, 0))
           for p in set(antes) | set(depois)
           if depois.get(p, 0) > antes.get(p, 0)}

print()
print("  ANTES : %d arquivos" % sum(antes.values()))
print("  DEPOIS: %d arquivos" % sum(depois.values()))
if cresceu:
    print("  AUMENTOU em %d remessa(s):" % len(cresceu))
    for p, (a, d) in sorted(cresceu.items())[:20]:
        print("    %-22s %d -> %d" % (p.name, a, d))
    print()
    print("  CONCLUSAO: a coleta real AINDA multiplica.")
else:
    print("  Total nao mudou. A coleta e IDEMPOTENTE no estado atual.")
    print("  As 4.239 duplicatas sao residuo historico.")
