"""Testa a dedup do outlook_reader com a assinatura real.

assinatura real:
    _salvar_anexo_unico(anexo, destino, nome, idx, hashes)

CENARIO A: um dicionario hashes compartilhado entre 3 chamadas.
           Simula uma unica execucao da coleta.
CENARIO B: dicionario novo a cada chamada.
           Simula tres execucoes separadas (dias diferentes).

Se A der 1 arquivo e B der 3, esta achada a causa das duplicatas:
a dedup nao atravessa execucoes.
"""
import inspect
import shutil
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import outlook_reader as o

fn = o._salvar_anexo_unico


class Anexo:
    def __init__(self, nome, dados):
        self.FileName = nome
        self.DisplayName = nome
        self.Type = 1
        self._d = dados

    def SaveAsFile(self, caminho):
        p = Path(caminho)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self._d)


CONTEUDO = b"GUIA FISCAL DARE teste de idempotencia " * 60
ANEXO = Anexo("guia.pdf", CONTEUDO)


def lista(pasta):
    return sorted(x.name for x in pasta.iterdir() if x.is_file())


def cenario(rotulo, compartilhar_hashes):
    base = Path(tempfile.mkdtemp(prefix="dedup_"))
    pasta = base / "18100000000001"
    pasta.mkdir()
    hashes = {}
    for i in range(1, 4):
        h = hashes if compartilhar_hashes else {}
        try:
            fn(ANEXO, pasta, "guia.pdf", i, h)
        except Exception as e:
            print("  %s: EXCECAO %s: %s" % (rotulo, type(e).__name__, e))
            shutil.rmtree(base, ignore_errors=True)
            return None
    final = lista(pasta)
    shutil.rmtree(base, ignore_errors=True)
    return final


print("=" * 74)
print("ASSINATURA")
print("=" * 74)
print("  %s" % inspect.signature(fn))
print()

print("=" * 74)
print("CENARIO A: hashes COMPARTILHADO (uma execucao)")
print("=" * 74)
a = cenario("A", True)
print("  3 chamadas -> %s" % (", ".join(a) if a else "erro"))
print()

print("=" * 74)
print("CENARIO B: hashes NOVO a cada chamada (execucoes separadas)")
print("=" * 74)
b = cenario("B", False)
print("  3 chamadas -> %s" % (", ".join(b) if b else "erro"))
print()

print("=" * 74)
print("VEREDITO")
print("=" * 74)
if a is None or b is None:
    print("  Inconclusivo: houve excecao.")
elif len(a) == 1 and len(b) == 1:
    print("  DEDUP COMPLETA. Funciona dentro e entre execucoes.")
    print("  As 4.239 duplicatas sao residuo de versoes antigas.")
elif len(a) == 1 and len(b) > 1:
    print("  ACHADO: dedup so vale DENTRO de uma execucao.")
    print("  Com hashes vazio, a mesma guia vira %d arquivos." % len(b))
    print("  Essa e a causa das duplicatas: cada coleta nao ve a anterior.")
    print("  A correcao e preencher 'hashes' varrendo o destino antes de")
    print("  comecar, ou comparar com os irmaos em _salvar_anexo_unico.")
else:
    print("  Multiplica ate dentro da mesma execucao.")
    print("  O hash nao esta barrando nada. Correcao na propria funcao.")

print()
print("=" * 74)
print("DE ONDE VEM O 'hashes' NO MODULO")
print("=" * 74)
fonte = Path("outlook_reader.py").read_text(encoding="utf-8-sig", errors="ignore")
for n, linha in enumerate(fonte.splitlines(), 1):
    if "hashes" in linha:
        print("  %4d | %s" % (n, linha.strip()[:88]))
