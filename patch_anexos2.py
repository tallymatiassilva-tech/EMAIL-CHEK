"""Filtra anexo por repeticao entre remessas, nao por tamanho.

POR QUE ESTE SCRIPT SUBSTITUI O ANTERIOR
    O filtro por tamanho (40 KB) apagaria comprovante colado no corpo do
    e-mail: ele chega como anexo inline chamado image00N.png e pode ter
    20 KB. O criterio correto e a repeticao entre remessas.

O CRITERIO
    1. arquivo temporario do Word (~WRD, ~$) -> descarta
    2. conteudo identico a arquivo que ja esta NESTA remessa -> descarta
    3. mesma imagem em 6+ remessas diferentes -> descarta (logo/assinatura)
    4. resto -> guarda

    PDF nunca entra no criterio 3: um comprovante de pagamento pode cobrir
    varias remessas e aparecer legitimamente em 29 pastas.

EVIDENCIA NA BASE ATUAL
    image004.jpg  11,1 KB em 37 remessas
    image_3.png   10,2 KB em 25
    image.png     11,2 KB em 25
    image_3.png  121,0 KB em 40   <- acima de qualquer corte por tamanho

USO
    python patch_anexos2.py            # valida sem gravar
    python patch_anexos2.py --aplicar  # grava
"""
import argparse
import ast
from pathlib import Path

ALVO = Path("outlook_reader.py")
BACKUP = Path("outlook_reader_antes_dedupe2.py.bak")

ANCORA_SETDEFAULT = '''    relatorio.setdefault("falhas", [])
    relatorio.setdefault("corpo", 0)'''

NOVO_SETDEFAULT = '''    relatorio.setdefault("falhas", [])
    relatorio.setdefault("corpo", 0)
    relatorio.setdefault("ignorados", 0)
    relatorio.setdefault("duplicados", 0)'''

ANCORA_LACO = '''    for i in range(1, total + 1):
        try:
            anexo = anexos.Item(i)
            nome = _nome_do_anexo(anexo, i)
            caminho = _nome_livre(destino / nome)
            anexo.SaveAsFile(str(caminho))
            salvos.append(caminho)
        except Exception as e:
            falhas.append(e)
            log.warning("Anexo %d nao salvo: %s", i, e)'''

NOVO_LACO = '''    vistos_hash = _indice_conteudo(destino)
    repeticao = _repeticao_entre_remessas(destino)

    for i in range(1, total + 1):
        temp = None
        try:
            anexo = anexos.Item(i)
            nome = _nome_do_anexo(anexo, i)

            # Grava em temporario: so o arquivo revela o conteudo, e e o
            # conteudo que decide se o anexo e documento ou assinatura.
            sufixo = Path(nome).suffix or ".bin"
            temp = destino / ("__tmp_%d%s" % (i, sufixo))
            anexo.SaveAsFile(str(temp))

            h = _hash_arquivo(temp)
            motivo = _decidir(nome, temp, h, vistos_hash, repeticao)
            if motivo:
                temp.unlink(missing_ok=True)
                temp = None
                if "nesta remessa" in motivo:
                    relatorio["duplicados"] += 1
                    log.info("Anexo %d ja existe: %s", i, nome)
                else:
                    relatorio["ignorados"] += 1
                    log.debug("Anexo %d ignorado (%s): %s", i, motivo, nome)
                continue

            caminho = _nome_livre(destino / nome)
            temp.rename(caminho)
            temp = None
            if h:
                vistos_hash.add(h)
            salvos.append(caminho)
        except Exception as e:
            falhas.append(e)
            log.warning("Anexo %d nao salvo: %s", i, e)
        finally:
            if temp is not None and temp.exists():
                try:
                    temp.unlink()
                except OSError:
                    pass'''

ANCORA_CORPO = '''        sufixo = EXT_POR_MIME.get("image/" + formato, "." + formato)
        alvo = _nome_livre(destino / ("corpo_imagem_%02d%s" % (n, sufixo)))
        try:
            alvo.write_bytes(bruto)
            salvos.append(alvo)'''

NOVO_CORPO = '''        sufixo = EXT_POR_MIME.get("image/" + formato, "." + formato)
        # Comprovante colado no corpo tambem nao pode duplicar na releitura.
        h = hashlib.sha256(bruto).hexdigest()
        if h in _indice_conteudo(destino):
            log.info("Imagem %d do corpo ja existe nesta remessa", n)
            continue
        alvo = _nome_livre(destino / ("corpo_imagem_%02d%s" % (n, sufixo)))
        try:
            alvo.write_bytes(bruto)
            salvos.append(alvo)'''

ANCORA_FUNCAO = "def _salvar_anexos(mensagem, destino: Path, relatorio: dict | None = None)"

HELPERS = '''# ---------------------------------------------------------------------------
# FILTRO DE ANEXO: TEMPORARIO E IMAGEM REPETIDA ENTRE REMESSAS
#
# O Outlook expoe como anexo tudo que esta embutido na mensagem, inclusive o
# logo e a assinatura do remetente. Essas imagens entram na pasta da remessa,
# nao sao documento nenhum e ainda poluem a classificacao.
#
# Mas comprovante colado no corpo do e-mail tambem chega como anexo inline,
# com FileName image00N.png, e pode ter menos de 20 KB. Tamanho nao separa
# logo de comprovante.
#
# O que separa e a REPETICAO ENTRE REMESSAS. Comprovante pertence a uma
# remessa. Assinatura nao: o mesmo arquivo byte a byte aparece em dezenas de
# remessas diferentes.
#
# Aplicado so a imagem. PDF nunca entra: um comprovante de pagamento pode
# cobrir varias remessas e aparecer legitimamente em dezenas de pastas.
# ---------------------------------------------------------------------------

MIN_REMESSAS_REPETIDAS = 6
EXT_IMAGEM = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}

# Cache por raiz de remessas. Montar custa alguns segundos; refazer a cada
# anexo seria inviavel.
_REPETICAO_POR_RAIZ: dict = {}

RE_TEMPORARIO = re.compile(r"^~\\$|^~wrd", re.IGNORECASE)


def _hash_arquivo(arquivo: Path) -> str:
    """Hash do conteudo. String vazia quando nao da para ler."""
    try:
        return hashlib.sha256(arquivo.read_bytes()).hexdigest()
    except OSError:
        return ""


def _indice_conteudo(pasta: Path) -> set:
    """Hashes dos arquivos que ja estao nesta pasta de remessa."""
    vistos = set()
    try:
        for item in pasta.iterdir():
            if not item.is_file():
                continue
            if item.name.startswith(("__tmp_", ".")):
                continue
            h = _hash_arquivo(item)
            if h:
                vistos.add(h)
    except OSError:
        pass
    return vistos


def _repeticao_entre_remessas(destino: Path) -> dict:
    """hash -> conjunto de remessas (pastas) que contem aquela imagem.

    Construido uma vez por raiz. A raiz e a pasta acima da remessa, porque
    destino e sempre <raiz>/<numero_remessa>.
    """
    raiz = Path(destino).resolve().parent
    chave = str(raiz)
    if chave in _REPETICAO_POR_RAIZ:
        return _REPETICAO_POR_RAIZ[chave]

    indice: dict = {}
    total = 0
    try:
        pastas = [p for p in raiz.iterdir() if p.is_dir()]
    except OSError:
        pastas = []
    for pasta in pastas:
        try:
            itens = list(pasta.iterdir())
        except OSError:
            continue
        for item in itens:
            if not item.is_file() or item.suffix.lower() not in EXT_IMAGEM:
                continue
            h = _hash_arquivo(item)
            if not h:
                continue
            indice.setdefault(h, set()).add(pasta.name)
            total += 1

    _REPETICAO_POR_RAIZ[chave] = indice
    log.info(
        "Repeticao entre remessas: %d imagem(ns) indexada(s) em %d pasta(s)",
        total,
        len(pastas),
    )
    return indice


def _decidir(nome: str, arquivo: Path, h: str, vistos_hash: set, repeticao: dict) -> str:
    """Motivo para descartar o anexo, ou string vazia para guardar."""
    if RE_TEMPORARIO.search(nome):
        return "arquivo temporario do Word"

    if h and h in vistos_hash:
        return "conteudo ja esta nesta remessa"

    if h and arquivo.suffix.lower() in EXT_IMAGEM:
        quantas = len(repeticao.get(h, ()))
        if quantas >= MIN_REMESSAS_REPETIDAS:
            return "mesma imagem em %d remessas" % quantas

    return ""


'''


def aplicar():
    raw = ALVO.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8-sig").replace("\r\n", "\n")

    if "_decidir" in src and "_repeticao_entre_remessas" in src:
        print("ja aplicado: outlook_reader.py tem o filtro por repeticao")
        return False

    if "_motivo_ignorar" in src or "LIMITE_IMAGEM_CORPO" in src:
        raise SystemExit(
            "ABORTADO: o filtro anterior (por tamanho, 40 KB) esta aplicado.\n"
            "  Restaure antes de seguir:\n"
            "    Copy-Item outlook_reader_antes_dedupe.py.bak outlook_reader.py\n"
            "  Se nao houver backup, descreva o estado atual e eu ajusto."
        )

    for trecho, motivo in (
        (ANCORA_SETDEFAULT, "bloco setdefault"),
        (ANCORA_LACO, "laco de gravacao"),
        (ANCORA_CORPO, "gravacao da imagem do corpo"),
        (ANCORA_FUNCAO, "def _salvar_anexos"),
    ):
        n = src.count(trecho)
        if n != 1:
            raise SystemExit("ABORTADO: %s aparece %d vez(es)" % (motivo, n))

    if "import hashlib" not in src:
        if "\nimport re\n" not in src:
            raise SystemExit("ABORTADO: nao achei onde inserir import hashlib")
        src = src.replace("\nimport re\n", "\nimport hashlib\nimport re\n", 1)

    src = src.replace(ANCORA_SETDEFAULT, NOVO_SETDEFAULT, 1)
    src = src.replace(ANCORA_LACO, NOVO_LACO, 1)
    src = src.replace(ANCORA_CORPO, NOVO_CORPO, 1)

    i = src.index(ANCORA_FUNCAO)
    src = src[:i] + HELPERS + src[i:]

    try:
        ast.parse(src)
    except SyntaxError as e:
        raise SystemExit("ABORTADO: sintaxe invalida apos o patch: %s" % e)

    if not BACKUP.exists():
        BACKUP.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("outlook_reader.py gravado | backup:", BACKUP)
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    src = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
    print("setdefault unico :", src.count(ANCORA_SETDEFAULT))
    print("laco unico       :", src.count(ANCORA_LACO))
    print("bloco corpo unico:", src.count(ANCORA_CORPO))
    print("funcao unica     :", src.count(ANCORA_FUNCAO))
    print("filtro antigo    :", ("_motivo_ignorar" in src or "LIMITE_IMAGEM_CORPO" in src))

    if not a.aplicar:
        print()
        print("nada gravado. Rode com --aplicar.")
    else:
        print()
        aplicar()
