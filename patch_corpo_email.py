import ast, hashlib, shutil, sys
from datetime import datetime
from pathlib import Path

ALVO = Path("outlook_reader.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: outlook_reader.py nao esta nesta pasta.")

raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

if "_extrair_imagens_do_corpo" in src:
    sys.exit("ABORTADO: o patch do corpo do e-mail ja esta aplicado.")

for marca in ("def _salvar_anexos(", "def processar_email(", "import re"):
    n = src.count(marca)
    if n != 1:
        sys.exit("ABORTADO: esperava 1 ocorrencia de %r, achei %d" % (marca, n))

NOVO = '''# Mapa MIME para extensao. Usado quando o anexo nao traz nome de arquivo.
EXT_POR_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tif",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}

PR_ATTACH_MIME_TAG = "http://schemas.microsoft.com/mapi/proptag/0x370E001F"

RE_IMAGEM_CORPO = re.compile(
    r"data:image/(?P<formato>[a-zA-Z0-9.+-]+);base64,(?P<dados>[A-Za-z0-9+/=\\s]{400,})"
)

_CARACTERES_INVALIDOS = set('<>:"/\\\\|?*')

def _limpar_nome(nome: str) -> str:
    """Remove do nome o que o Windows nao aceita em arquivo."""
    limpo = "".join("-" if c in _CARACTERES_INVALIDOS else c for c in (nome or ""))
    return limpo.strip(" .")

def _nome_livre(caminho: Path) -> Path:
    """Devolve um caminho que ainda nao existe, somando _1, _2...

    Dois anexos com o mesmo nome na mesma remessa precisam conviver: o
    comprovante pode chegar como image001.png em dois e-mails.
    """
    if not caminho.exists():
        return caminho
    n = 1
    while True:
        tentativa = caminho.parent / ("%s_%d%s" % (caminho.stem, n, caminho.suffix))
        if not tentativa.exists():
            return tentativa
        n += 1

def _sufixo_por_mime(anexo) -> str:
    """Extensao deduzida do MIME do anexo. Vazio quando nao da."""
    try:
        mime = anexo.PropertyAccessor.GetProperty(PR_ATTACH_MIME_TAG)
    except Exception:
        return ""
    if not isinstance(mime, str):
        return ""
    return EXT_POR_MIME.get(mime.strip().lower(), "")

def _nome_do_anexo(anexo, indice: int) -> str:
    """Nome de arquivo para gravar o anexo.

    FileName vem vazio em imagem embutida no corpo e em objeto OLE. A
    versao anterior descartava o anexo nesse caso com um continue mudo,
    e o comprovante do cliente sumia sem deixar rastro no log.

    A ordem de tentativa e FileName, DisplayName, e por fim um nome
    generico com a extensao deduzida do MIME.
    """
    for atributo in ("FileName", "DisplayName"):
        bruto = getattr(anexo, atributo, "")
        nome = _limpar_nome(str(bruto or ""))
        if not nome:
            continue
        if not Path(nome).suffix:
            nome += _sufixo_por_mime(anexo)
        return nome
    return "anexo_%02d%s" % (indice, _sufixo_por_mime(anexo) or ".dat")

def _extrair_imagens_do_corpo(mensagem, destino: Path) -> list[Path]:
    """Salva imagens coladas como base64 dentro do HTML do e-mail.

    Alguns clientes colam o comprovante direto no corpo, e o Outlook nao
    cria anexo nenhum: o documento so existe como data URI no HTML.
    Nesses casos Attachments.Count e zero e nao havia o que baixar.
    """
    try:
        html = mensagem.HTMLBody or ""
    except Exception as e:
        log.debug("HTMLBody ilegivel: %s", e)
        return []

    if not html or "base64," not in html:
        return []

    salvos = []
    for n, achado in enumerate(RE_IMAGEM_CORPO.finditer(html), 1):
        formato = achado.group("formato").lower().replace("jpeg", "jpg")
        dados = re.sub(r"\\s+", "", achado.group("dados"))
        try:
            bruto = base64.b64decode(dados + "=" * (-len(dados) % 4))
        except Exception as e:
            log.warning("Imagem %d do corpo nao decodificada: %s", n, e)
            continue
        if len(bruto) < 2048:
            log.debug(
                "Imagem %d do corpo ignorada por tamanho: %d bytes", n, len(bruto)
            )
            continue
        sufixo = EXT_POR_MIME.get("image/" + formato, "." + formato)
        alvo = _nome_livre(destino / ("corpo_imagem_%02d%s" % (n, sufixo)))
        try:
            alvo.write_bytes(bruto)
            salvos.append(alvo)
        except OSError as e:
            log.warning("Falha ao gravar %s: %s", alvo.name, e)

    if salvos:
        log.info("Corpo do e-mail: %d imagem(ns) extraida(s)", len(salvos))
    return salvos

def _salvar_anexos(mensagem, destino: Path, relatorio: dict | None = None) -> list[Path]:
    """Salva anexos em disco. Nao altera nada no e-mail.

    Cobre as tres origens em que o comprovante do cliente costuma vir:
    1. anexo normal, com nome de arquivo;
    2. anexo sem nome, tipico de imagem embutida no corpo;
    3. imagem como base64 no HTML, que nem vira anexo.

    relatorio recebe as falhas e quantas imagens vieram do corpo, para o
    chamador registrar o motivo em vez de perder o anexo em silencio.

    Se houver anexo e nenhum puder ser salvo, a excecao sobe. O chamador
    precisa saber, para nao marcar o e-mail como processado e queimar o
    documento para sempre.
    """
    if relatorio is None:
        relatorio = {}
    relatorio.setdefault("falhas", [])
    relatorio.setdefault("corpo", 0)

    salvos: list[Path] = []
    falhas = []

    try:
        anexos = mensagem.Attachments
        total = int(anexos.Count)
    except Exception as e:
        log.warning("Nao consegui ler os anexos: %s", e)
        anexos, total = None, 0

    for i in range(1, total + 1):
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

    if not salvos and falhas:
        raise falhas[0]
    return salvos

'''

i = src.index("def _salvar_anexos(")
j = src.index("def processar_email(")
if j <= i:
    sys.exit("ABORTADO: ordem inesperada das funcoes.")

src = src[:i] + NOVO + src[j:]

ANTES = "    anexos = _salvar_anexos(mensagem, destino)\n"
DEPOIS = (
    "    relatorio: dict = {}\n"
    "    anexos = _salvar_anexos(mensagem, destino, relatorio)\n"
    "    if relatorio.get(\"falhas\"):\n"
    "        log.warning(\n"
    "            \"E-mail %s: %d anexo(s) nao salvo(s): %s\",\n"
    "            entry_id[:20],\n"
    "            len(relatorio[\"falhas\"]),\n"
    "            \"; \".join(str(f) for f in relatorio[\"falhas\"]),\n"
    "        )\n"
    "    if relatorio.get(\"corpo\"):\n"
    "        log.info(\n"
    "            \"E-mail %s: %d imagem(ns) extraida(s) do corpo\",\n"
    "            entry_id[:20],\n"
    "            relatorio[\"corpo\"],\n"
    "        )\n"
)
if src.count(ANTES) != 1:
    sys.exit("ABORTADO: nao achei a chamada de _salvar_anexos em processar_email.")
src = src.replace(ANTES, DEPOIS, 1)

src = src.replace("import re\n", "import base64\nimport re\n", 1)

for obrig in ("import base64", "_extrair_imagens_do_corpo", "_nome_do_anexo", "PR_ATTACH_MIME_TAG"):
    if obrig not in src:
        sys.exit("ABORTADO: falta %r no resultado." % obrig)

ast.parse(src)

bak = Path("outlook_reader_antes_corpo_%s.py" % datetime.now().strftime("%Y%m%d_%H%M%S"))
shutil.copy2(ALVO, bak)
if hashlib.sha256(bak.read_bytes()).hexdigest() != hashlib.sha256(raw).hexdigest():
    sys.exit("ABORTADO: backup nao confere.")

ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print("PATCH APLICADO em outlook_reader.py")
print("backup:", bak.name)
