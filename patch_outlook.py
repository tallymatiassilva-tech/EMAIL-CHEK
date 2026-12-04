"""Patch de deduplicacao por conteudo em outlook_reader.py.

Colar codigo Python no PowerShell nao edita arquivo: o console le o texto
como comando. Este script faz a edicao no arquivo e confere a sintaxe.

USO
    python patch_outlook.py            # mostra o que mudaria
    python patch_outlook.py --aplicar  # grava
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ALVO = Path("outlook_reader.py")
APLICAR = "--aplicar" in sys.argv

HELPERS = """import hashlib

TMP = "~tmp_anexo_"


def _sha256_arquivo(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for bloco in iter(lambda: fh.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _hashes_da_pasta(destino: Path) -> dict:
    \"\"\"sha256 -> nome do arquivo, de tudo que ja existe na pasta.\"\"\"
    out = {}
    for a in destino.iterdir():
        if not a.is_file() or a.name.startswith(TMP):
            continue
        try:
            out.setdefault(_sha256_arquivo(a), a.name)
        except OSError:
            pass
    return out


def _salvar_anexo_unico(anexo, destino: Path, nome: str, idx: int, hashes: dict):
    \"\"\"Salva o anexo SO se o conteudo ainda nao existir na pasta.

    Devolve (caminho, novo):
      (caminho, True)   gravou agora
      (caminho, False)  conteudo identico ja estava la; caminho aponta para ele
      (None, False)     falhou
    \"\"\"
    tmp = destino / ("%s%04d_%s" % (TMP, idx, nome))
    try:
        anexo.SaveAsFile(str(tmp))
    except Exception as e:
        try:
            tmp.unlink()
        except OSError:
            pass
        log.warning("Falha ao gravar %s: %s", nome, e)
        return None, False

    if not tmp.exists():
        return None, False

    try:
        chave = _sha256_arquivo(tmp)
    except OSError as e:
        log.warning("Hash de %s falhou: %s", nome, e)
        return tmp, True

    ja = hashes.get(chave)
    if ja:
        try:
            tmp.unlink()
        except OSError:
            pass
        log.info("Anexo %s igual a %s, descartado", nome, ja)
        return destino / ja, False

    final = _nome_livre(destino / nome)
    try:
        tmp.rename(final)
    except OSError:
        final = tmp
    hashes[chave] = final.name
    return final, True


def _gravar_bytes_unico(destino: Path, nome: str, dados: bytes, hashes: dict):
    \"\"\"Mesma regra, para bytes em memoria (imagem do corpo do e-mail).\"\"\"
    chave = hashlib.sha256(dados).hexdigest()
    ja = hashes.get(chave)
    if ja:
        return destino / ja, False
    final = _nome_livre(destino / nome)
    final.write_bytes(dados)
    hashes[chave] = final.name
    return final, True
"""

VELHO = """    for i in range(1, total + 1):
        try:
            anexo = anexos.Item(i)
            nome = _nome_do_anexo(anexo, i)
            caminho = _nome_livre(destino / nome)
            anexo.SaveAsFile(str(caminho))
            salvos.append(caminho)
        except Exception as e:
            falhas.append(e)
            log.warning("Anexo %d nao salvo: %s", i, e)

    corpo = _extrair_imagens_do_corpo(mensagem, destino)
    salvos.extend(corpo)

    relatorio["falhas"] = falhas
    relatorio["corpo"] = len(corpo)
"""

NOVO = """    hashes = _hashes_da_pasta(destino)
    duplicados = []

    for i in range(1, total + 1):
        try:
            anexo = anexos.Item(i)
            nome = _nome_do_anexo(anexo, i)
            caminho, novo = _salvar_anexo_unico(anexo, destino, nome, i, hashes)
            if caminho is None:
                falhas.append(RuntimeError("anexo %d nao gravado" % i))
                continue
            salvos.append(caminho)
            if not novo:
                duplicados.append(nome)
        except Exception as e:
            falhas.append(e)
            log.warning("Anexo %d nao salvo: %s", i, e)

    corpo = _extrair_imagens_do_corpo(mensagem, destino, hashes)
    salvos.extend(corpo)

    relatorio["falhas"] = falhas
    relatorio["corpo"] = len(corpo)
    relatorio["duplicados"] = duplicados
"""

ASSIN_VELHA = "def _extrair_imagens_do_corpo(mensagem, destino: Path) -> list[Path]:"
ASSIN_NOVA = ("def _extrair_imagens_do_corpo(\n"
              "    mensagem, destino: Path, hashes: dict | None = None\n"
              ") -> list[Path]:")

ANCORA = ("    salvos = []\n"
          "    for n, achado in enumerate(RE_IMAGEM_CORPO.finditer(html), 1):")
ANCORA_NOVA = ("    hashes = {} if hashes is None else hashes\n\n"
               + ANCORA)

WRITE = re.compile(
    r"(?P<ind>[ \t]+)(?P<var>[A-Za-z_]\w*) = _nome_livre\(destino / (?P<nome>[^\n]+?)\)\n"
    r"(?P=ind)(?P=var)\.write_bytes\((?P<dados>[^\n]+?)\)\n"
)


def corpo_atual(t):
    i = t.find("def _extrair_imagens_do_corpo")
    if i < 0:
        return ""
    j = t.find("\ndef ", i + 10)
    return t[i:j if j > 0 else len(t)]


def troca(m):
    return "%s%s, _novo = _gravar_bytes_unico(destino, %s, %s, hashes)\n" % (
        m.group("ind"), m.group("var"), m.group("nome"), m.group("dados"))


def main():
    if not ALVO.is_file():
        raise SystemExit("arquivo nao encontrado: %s" % ALVO)

    txt = ALVO.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in txt else "\n"
    t = txt.replace("\r\n", "\n")
    feitos = []

    if "def _salvar_anexo_unico(" in t:
        feitos.append("helpers: ja presentes")
    else:
        alvo = "def _nome_livre(caminho: Path) -> Path:"
        if t.count(alvo) != 1:
            raise SystemExit("ancora _nome_livre nao unica: %d" % t.count(alvo))
        t = t.replace(alvo, HELPERS + "\n\n" + alvo, 1)
        feitos.append("helpers: inseridos antes de _nome_livre")

    n = t.count(VELHO)
    if n == 1:
        t = t.replace(VELHO, NOVO, 1)
        feitos.append("laco de anexos: trocado por versao com hash")
    elif "def _salvar_anexo_unico(" in t and NOVO.splitlines()[0] in t:
        feitos.append("laco de anexos: ja trocado")
    else:
        raise SystemExit("bloco do laco nao encontrado (%d ocorrencias)" % n)

    if "hashes: dict | None = None" in t:
        feitos.append("corpo: assinatura ja ajustada")
    else:
        if t.count(ASSIN_VELHA) != 1:
            feitos.append("corpo: ASSINATURA NAO ENCONTRADA")
        else:
            t = t.replace(ASSIN_VELHA, ASSIN_NOVA, 1)
            if t.count(ANCORA) == 1:
                t = t.replace(ANCORA, ANCORA_NOVA, 1)
                feitos.append("corpo: assinatura e mapa de hashes")
            else:
                feitos.append("corpo: ancora salvos=[] nao unica")

        novo_t, k = WRITE.subn(troca, t)
        if k:
            t = novo_t
            feitos.append("corpo: %d gravacao(oes) por bytes trocadas" % k)
        else:
            feitos.append("corpo: GRAVACAO NAO TROCADA (ver bloco abaixo)")

    proposto = t.replace("\n", nl)
    try:
        compile(proposto, str(ALVO), "exec")
    except SyntaxError as e:
        raise SystemExit("proposta invalida, nada gravado: linha %s: %s"
                         % (e.lineno, e.msg))

    print("=" * 68)
    for f in feitos:
        print("  ", f)
    print("=" * 68)

    if "GRAVACAO NAO TROCADA" in " ".join(feitos):
        print("\nbloco atual de _extrair_imagens_do_corpo:\n")
        print(corpo_atual(t))
        print("\nnao gravei nada. Cole a saida acima para eu fechar o patch.")
        return

    if not APLICAR:
        print("\nSINTAXE OK. Nada foi gravado. Use --aplicar")
        return

    d = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ALVO, d / ALVO.name)
    ALVO.write_bytes(proposto.encode("utf-8"))
    print("\ngravado. backup em %s" % d)
    print("rode: python patch_outlook.py    (deve dizer tudo ja aplicado)")


if __name__ == "__main__":
    main()
