"""Prova se processar e-mail ainda multiplica anexos.

Nao abre Outlook. Chama _salvar_anexos, que e a funcao real onde a
coleta grava anexos, com uma mensagem falsa.

CENARIOS
  A  mesmo e-mail processado 3x (3 execucoes separadas)
     esperado: nenhum arquivo novo a partir do 2o
  B  mesmo conteudo, nome diferente
     esperado: nao cria copia (dedup e por sha256, nao por nome)
  C  mesmo nome, conteudo DIFERENTE
     esperado: CRIA arquivo novo (guia retificada precisa sobreviver)

Tambem conta quantas vezes _hashes_da_pasta e chamada, para medir o
custo real de cada mensagem processada.
"""
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import outlook_reader as o


class FakeAnexo:
    def __init__(self, nome, dados, idx):
        self.FileName = nome
        self.DisplayName = nome
        self.Type = 1
        self.Size = len(dados)
        self.Index = idx
        self._dados = dados

    def SaveAsFile(self, caminho):
        p = Path(caminho)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self._dados)


class FakeAnexos:
    def __init__(self, anexos):
        self._lista = anexos

    @property
    def Count(self):
        return len(self._lista)

    def Item(self, i):
        return self._lista[i - 1]


class FakeMsg:
    def __init__(self, anexos):
        self.Attachments = FakeAnexos(anexos)
        self.HTMLBody = ""
        self.Subject = "teste"
        self.EntryID = "x"


# instrumenta o indice do disco
CALLS = {"hashes_da_pasta": 0}
_orig = o._hashes_da_pasta


def _contando(destino):
    CALLS["hashes_da_pasta"] += 1
    return _orig(destino)


o._hashes_da_pasta = _contando

GUIA = b"%PDF-1.4 GUIA FISCAL DARE vencimento 29/11/2026 " * 40
COMP = b"%PDF-1.4 COMPROVANTE BANCO DO BRASIL autenticacao 123 " * 40
GUIA_NOVA = b"%PDF-1.4 GUIA FISCAL DARE RETIFICADA vencimento 29/11/2026 " * 40


def contar(pasta):
    return sorted(x.name for x in pasta.iterdir() if x.is_file())


def processar(pasta, anexos):
    """Uma execucao da coleta sobre a pasta."""
    rel = {}
    salvos = o._salvar_anexos(FakeMsg(anexos), pasta, rel)
    return [Path(s).name for s in salvos], rel


base = Path(tempfile.mkdtemp(prefix="emaildup_"))
pasta = base / "18100000000001"
pasta.mkdir()

print("=" * 76)
print("0. PREPARO")
print("=" * 76)
print("  pasta de teste: %s" % pasta)
print("  _salvar_anexos: %s" % o._salvar_anexos.__name__)

# ---------------------------------------------------------------- A
print()
print("=" * 76)
print("A. MESMO E-MAIL PROCESSADO 3 VEZES (execucoes separadas)")
print("=" * 76)

msg = [FakeAnexo("guia.pdf", GUIA, 1), FakeAnexo("comprovante.png", COMP, 2)]
for k in range(1, 4):
    salvos, rel = processar(pasta, msg)
    print("  execucao %d -> %d arquivo(s) na pasta: %s"
          % (k, len(contar(pasta)), ", ".join(contar(pasta))))
    if rel.get("duplicados"):
        print("       reconhecidos como duplicata: %s" % ", ".join(rel["duplicados"]))

a = contar(pasta)
print()
print("  RESULTADO A: %d arquivo(s) apos 3 execucoes" % len(a))
print("  %s" % ("OK: nao multiplicou." if len(a) == 2
                else "PROBLEMA: multiplicou (%d, esperado 2)." % len(a)))

# ---------------------------------------------------------------- B
print()
print("=" * 76)
print("B. MESMO CONTEUDO, NOME DIFERENTE")
print("=" * 76)

antes_b = set(contar(pasta))
salvos, rel = processar(pasta, [FakeAnexo("guia_copia.pdf", GUIA, 1)])
depois_b = set(contar(pasta))

print("  antes : %s" % ", ".join(sorted(antes_b)))
print("  depois: %s" % ", ".join(sorted(depois_b)))
novos_b = depois_b - antes_b
print()
print("  RESULTADO B: %d arquivo(s) novo(s): %s"
      % (len(novos_b), ", ".join(sorted(novos_b)) or "(nenhum)"))
print("  %s" % ("OK: dedup por conteudo, nao por nome." if not novos_b
                else "ATENCAO: criou copia com outro nome."))

# ---------------------------------------------------------------- C
print()
print("=" * 76)
print("C. MESMO NOME, CONTEUDO DIFERENTE (guia retificada)")
print("=" * 76)

antes_c = set(contar(pasta))
salvos, rel = processar(pasta, [FakeAnexo("guia.pdf", GUIA_NOVA, 1)])
depois_c = set(contar(pasta))
novos_c = depois_c - antes_c

print("  novos: %s" % (", ".join(sorted(novos_c)) or "(nenhum)"))
print()
if novos_c:
    print("  RESULTADO C: OK. Documento distinto foi preservado.")
else:
    print("  RESULTADO C: PERIGO. Conteudo diferente foi descartado.")
    print("  Isso apagaria guia retificada. Nao aplique limpeza nenhuma.")

# ---------------------------------------------------------------- custo
print()
print("=" * 76)
print("CUSTO POR MENSAGEM")
print("=" * 76)
print("  _hashes_da_pasta foi chamada %d vez(es) em 5 execucoes."
      % CALLS["hashes_da_pasta"])
print("  Cada chamada le e calcula sha256 de TODOS os arquivos da pasta.")
print("  Pasta com %d arquivos -> ate %d leituras so nesta mensagem."
      % (len(contar(pasta)), len(contar(pasta)) * CALLS["hashes_da_pasta"]))

# ---------------------------------------------------------------- veredito
print()
print("=" * 76)
print("VEREDITO FINAL")
print("=" * 76)
ok_a = len(a) == 2
ok_b = not novos_b
ok_c = bool(novos_c)

if ok_a and ok_b and ok_c:
    print("  A coleta NAO duplica. Os tres cenarios se comportaram como deviam:")
    print("    - reprocessar o mesmo e-mail nao cria arquivo")
    print("    - conteudo igual com outro nome nao cria arquivo")
    print("    - conteudo diferente com mesmo nome cria arquivo (correto)")
    print()
    print("  Conclusao: as copias que voce encontrou sao de versoes")
    print("  anteriores do extrator. A limpeza das pastas e definitiva.")
elif ok_a and ok_c and not ok_b:
    print("  Duplica so quando o nome muda. Menos grave, mas gera lixo.")
elif not ok_a:
    print("  AINDA DUPLICA ao reprocessar o mesmo e-mail.")
    print("  O alvo do conserto e _salvar_anexos, nao as pastas.")
else:
    print("  Um dos cenarios falhou. Veja acima qual.")

print()
print("  Pasta temporaria mantida para inspecao:")
print("    %s" % base)
print("  apagar depois: Remove-Item '%s' -Recurse" % base)
