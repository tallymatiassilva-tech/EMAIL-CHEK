"""visualizador.py v12: seleção de texto nos TRÊS documentos.

POR QUE SÓ A GUIA FUNCIONAVA
  A v11 desenha a camada de texto a partir da camada do PDF. Guia quase
  sempre e PDF com texto; comprovante Jadlog e do cliente costumam vir
  como imagem (image.png, image001.jpg) ou PDF escaneado, sem camada.
  Sem texto, nao ha o que selecionar.

CORRECAO
  Quando o PDF nao tem camada, e tambem para arquivos de imagem, o texto
  e obtido por OCR (pytesseract) e desenhado sobre a imagem do mesmo
  jeito: transparente, na posicao de cada linha.

  OCR roda so na pagina exibida e fica em cache por arquivo. A primeira
  visualizacao de um comprovante escaneado demora alguns segundos.

MANTIDO
  Zoom com rolagem (v10), abas por documento, aba "Texto do arquivo",
  botao de download. mostrar_documentos mantem a assinatura.

USO
  python selecao_tres.py            # mostra
  python selecao_tres.py --aplicar  # grava, com backup
"""
import ast
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
VIZ = Path("visualizador.py")

NOVO = '''"""Visualizacao dos documentos originais de uma remessa. v12.

MUDOU NA v12
  SELECAO DE TEXTO NOS TRES DOCUMENTOS, NAO SO NA GUIA.
  Guia costuma ser PDF com camada de texto. Comprovante Jadlog e do
  cliente costumam ser imagem (image.png) ou PDF escaneado, sem camada.
  Nesses casos o texto passa a ser obtido por OCR e desenhado sobre a
  imagem, do mesmo jeito: transparente, na posicao de cada linha.

MUDOU NA v11
  Cada linha de texto e desenhada sobre a imagem em cor transparente.
  Arrastar seleciona, Ctrl+C copia. Mesmo mecanismo do leitor de PDF.

MUDOU NA v10
  A imagem ampliada fica num div com overflow:auto, que cria barra
  horizontal e vertical. st.image nao serve: ele corta o excedente.

MANTIDO DA v8
  Uma aba por documento, aba "Texto do arquivo", botao de download e
  aviso de arquivo ausente. A assinatura nao muda.

CUSTO DO OCR
  Roda so na pagina exibida e fica em cache por arquivo. A primeira
  abertura de um comprovante escaneado leva alguns segundos.
"""
import base64
import html
from io import BytesIO
from pathlib import Path

import streamlit as st

EXT_IMAGEM = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}

ROTULOS = {
    "caminho_guia": "Guia",
    "caminho_comp_jadlog": "Comprovante Jadlog",
    "caminho_comp_cliente": "Comprovante do cliente",
}

ABAS = {
    "caminho_guia": "Guia",
    "caminho_comp_jadlog": "Jadlog",
    "caminho_comp_cliente": "Cliente",
}

LIMITE_DOWNLOAD_MB = 20

LARGURA_BASE_PX = 700
ZOOM_MIN = 1.0
DPI_MAX = 300
MAX_LINHAS_CAMADA = 500
ALTURA_JANELA = "72vh"


def _fitz():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


def _registro(remessa):
    """Linha da remessa no banco, como dict, ou None."""
    import database as db

    sql = (
        "SELECT caminho_guia, caminho_comp_jadlog, caminho_comp_cliente "
        "FROM reembolsos WHERE numero_remessa = ?"
    )

    if hasattr(db, "cursor"):
        try:
            with db.cursor() as cur:
                cur.execute(sql, (remessa,))
                linha = cur.fetchone()
            if linha:
                return dict(linha)
        except Exception:
            pass

    if hasattr(db, "buscar_por_remessa"):
        try:
            r = db.buscar_por_remessa(remessa)
            if r:
                return dict(r)
        except Exception:
            pass

    if hasattr(db, "consultar"):
        try:
            for r in db.consultar(sql, (remessa,)):
                return dict(r)
        except Exception:
            pass

    return None


def documentos_da_remessa(remessa):
    try:
        registro = _registro(remessa)
    except Exception as e:
        st.error("Falha ao consultar a remessa: %s" % e)
        return []

    if not registro:
        st.warning("Remessa %s nao encontrada no banco." % remessa)
        return []

    return [
        {"campo": c, "caminho": str(registro.get(c) or "").strip()}
        for c in ROTULOS
    ]


def _largura_px(zoom):
    try:
        z = float(zoom)
    except (TypeError, ValueError):
        z = 1.0
    z = max(ZOOM_MIN, z)
    return max(120, int(LARGURA_BASE_PX * z))


def _bytes_imagem(dados):
    if isinstance(dados, (bytes, bytearray)):
        return bytes(dados)
    try:
        p = Path(str(dados))
        if p.is_file():
            return p.read_bytes()
    except Exception:
        pass
    return None


def _ext_imagem(dados):
    if isinstance(dados, (bytes, bytearray)):
        return "png"
    try:
        ext = Path(str(dados)).suffix.lower().lstrip(".")
    except Exception:
        return "png"
    return "jpeg" if ext == "jpg" else (ext or "png")


def _desenhar(bruto, caixas, origem, largura, ext):
    """Imagem com as linhas de texto por cima, transparentes e selecionaveis.

    caixas  lista de (x0, y0, x1, y1, texto)
    origem  largura em que as caixas foram medidas (pontos do PDF ou px)
    """
    b64 = base64.b64encode(bruto).decode("ascii")
    base = float(origem or 0) or 1.0
    escala = largura / base

    partes = []
    for x0, y0, x1, y1, txt in caixas[:MAX_LINHAS_CAMADA]:
        esq = x0 * escala
        topo = y0 * escala
        alt = max(1.0, (y1 - y0) * escala)
        larg = max(1.0, (x1 - x0) * escala)
        fonte = max(1.0, alt * 0.92)
        partes.append(
            '<span style="position:absolute;left:%.1fpx;top:%.1fpx;'
            'width:%.1fpx;height:%.1fpx;font-size:%.1fpx;'
            'line-height:%.1fpx;color:transparent;white-space:pre;'
            'overflow:hidden;user-select:text;cursor:text;">%s</span>'
            % (esq, topo, larg, alt, fonte, alt, html.escape(txt))
        )

    st.markdown(
        '<div style="max-height:%s;overflow:auto;border:1px solid #d5d5d5;'
        'border-radius:8px;padding:8px;background:#f7f7f7;">' % ALTURA_JANELA
        + '<div style="position:relative;width:%dpx;">' % largura
        + '<img src="data:image/%s;base64,%s" style="width:100%%;'
        'display:block;user-select:none;">' % (ext, b64)
        + "".join(partes)
        + "</div></div>",
        unsafe_allow_html=True,
    )


def _simples(dados, largura):
    """Imagem sem texto selecionavel."""
    try:
        st.image(dados, width=largura)
    except TypeError:
        st.image(dados, use_container_width=True)


@st.cache_data(show_spinner=False, max_entries=80)
def _paginas(caminho, mtime, tamanho, dpi):
    fitz = _fitz()
    paginas = []
    doc = fitz.open(caminho)
    try:
        for pagina in doc:
            paginas.append(pagina.get_pixmap(dpi=dpi).tobytes("png"))
    finally:
        doc.close()
    return paginas


@st.cache_data(show_spinner=False, max_entries=40)
def _camada(caminho, mtime, tamanho):
    """Caixa de cada linha de texto do PDF, por pagina."""
    fitz = _fitz()
    saida = []
    doc = fitz.open(caminho)
    try:
        for pagina in doc:
            r = pagina.rect
            linhas = []
            dados = pagina.get_text("dict")
            for bloco in dados.get("blocks", []):
                for ln in bloco.get("lines", []):
                    txt = "".join(s.get("text", "") for s in ln.get("spans", []))
                    if not txt.strip():
                        continue
                    x0, y0, x1, y1 = ln.get("bbox") or (0, 0, 0, 0)
                    linhas.append((x0, y0, x1, y1, txt))
                    if len(linhas) >= MAX_LINHAS_CAMADA:
                        break
                if len(linhas) >= MAX_LINHAS_CAMADA:
                    break
            saida.append({"w": r.width, "h": r.height, "linhas": linhas})
    finally:
        doc.close()
    return saida


@st.cache_data(show_spinner=False, max_entries=40)
def _ocr(bruto):
    """Linhas de texto por OCR na imagem. Devolve (largura_px, caixas).

    Usado quando nao existe camada de texto: comprovante em imagem ou PDF
    escaneado. Sem isso, so a guia permitia selecionar.
    """
    if not bruto:
        return None
    try:
        from PIL import Image
        import pytesseract
        from pytesseract import Output
    except Exception:
        return None

    try:
        img = Image.open(BytesIO(bruto))
    except Exception:
        return None

    dados = None
    for idioma in ("por", None):
        try:
            if idioma:
                dados = pytesseract.image_to_data(
                    img, lang=idioma, output_type=Output.DICT)
            else:
                dados = pytesseract.image_to_data(
                    img, output_type=Output.DICT)
            break
        except Exception:
            dados = None
    if not dados:
        return None

    grupos = {}
    total = len(dados.get("text", []))
    for i in range(total):
        txt = (dados["text"][i] or "").strip()
        if not txt:
            continue
        chave = (dados["block_num"][i], dados["par_num"][i],
                 dados["line_num"][i])
        x = dados["left"][i]
        y = dados["top"][i]
        w = dados["width"][i]
        h = dados["height"][i]
        if chave in grupos:
            a = grupos[chave]
            grupos[chave] = (min(a[0], x), min(a[1], y),
                             max(a[2], x + w), max(a[3], y + h),
                             a[4] + " " + txt)
        else:
            grupos[chave] = (x, y, x + w, y + h, txt)

    linhas = [v for _, v in sorted(grupos.items())]
    if not linhas:
        return None
    return (img.width, linhas)


@st.cache_data(show_spinner=False, max_entries=80)
def _texto(caminho, mtime, tamanho):
    fitz = _fitz()
    partes = []
    doc = fitz.open(caminho)
    try:
        for pagina in doc:
            partes.append(pagina.get_text("text"))
    finally:
        doc.close()
    return chr(10).join(partes).strip()


def _botao_download(caminho, chave):
    tamanho_mb = caminho.stat().st_size / (1024 * 1024)
    if tamanho_mb > LIMITE_DOWNLOAD_MB:
        st.caption("Arquivo grande (%.0f MB). Use o caminho exibido acima."
                   % tamanho_mb)
        return
    try:
        dados = caminho.read_bytes()
    except OSError as e:
        st.caption("Download indisponivel: %s" % e)
        return
    st.download_button(
        "Baixar %s" % caminho.name,
        data=dados,
        file_name=caminho.name,
        mime="application/pdf" if caminho.suffix.lower() == ".pdf" else None,
        key="dl_%s" % chave,
    )


def _corpo_documento(caminho, dpi, max_paginas, chave, ext, zoom):
    st.caption("%s  |  %.2f MB" % (caminho.name,
                                   caminho.stat().st_size / (1024 * 1024)))
    largura = _largura_px(zoom)
    stt = caminho.stat()

    try:
        if ext == ".pdf":
            paginas = _paginas(str(caminho), stt.st_mtime, stt.st_size, dpi)
            if not paginas:
                st.info("PDF sem pagina legivel.")
                return

            if len(paginas) == 1:
                indice = 0
            else:
                total = len(paginas)
                escolha = st.selectbox(
                    "Pagina",
                    options=list(range(1, min(total, max_paginas) + 1)),
                    format_func=lambda n: "Pagina %d de %d" % (n, total),
                    key="pg_%s" % chave,
                )
                indice = escolha - 1
                if total > max_paginas:
                    st.caption("PDF com %d paginas. Mostrando as %d primeiras."
                               % (total, max_paginas))

            bruto = paginas[indice]
            camada = []
            try:
                camada = _camada(str(caminho), stt.st_mtime, stt.st_size)
            except Exception:
                camada = []

            page = camada[indice] if indice < len(camada) else None
            if page and page.get("linhas"):
                _desenhar(bruto, page["linhas"], page["w"], largura, "png")
                return

            ocr = _ocr(bruto)
            if ocr:
                st.caption("Texto reconhecido por OCR nesta pagina.")
                _desenhar(bruto, ocr[1], ocr[0], largura, "png")
                return

            _simples(bruto, largura)
            st.caption("Sem camada de texto e OCR indisponivel: "
                       "nao ha o que selecionar nesta pagina.")
            return

        if ext in EXT_IMAGEM:
            bruto = _bytes_imagem(str(caminho))
            if bruto is None:
                st.warning("Nao consegui ler a imagem.")
                return
            ocr = _ocr(bruto)
            if ocr:
                st.caption("Texto reconhecido por OCR nesta imagem.")
                _desenhar(bruto, ocr[1], ocr[0], largura, _ext_imagem(str(caminho)))
                return
            _simples(str(caminho), largura)
            st.caption("OCR indisponivel: a imagem aparece sem selecao.")
            return

        st.info("Formato nao renderizavel: %s" % ext)
    except Exception as e:
        st.warning("Falha ao renderizar: %s" % e)

    _botao_download(caminho, chave)


def _corpo_texto(caminho, chave):
    try:
        stt = caminho.stat()
        t = _texto(str(caminho), stt.st_mtime, stt.st_size)
    except Exception as e:
        st.warning("Texto nao disponivel: %s" % e)
        return

    if not t:
        try:
            bruto = caminho.read_bytes()
            ocr = _ocr(bruto) if caminho.suffix.lower() in EXT_IMAGEM else None
        except Exception:
            ocr = None
        if ocr:
            st.caption("Texto obtido por OCR de %s" % caminho.name)
            st.code(chr(10).join(c[4] for c in ocr[1]), language=None)
            return
        st.info("Sem camada de texto. O OCR nao conseguiu ler este arquivo.")
        return

    st.caption("%d caracteres lidos de %s" % (len(t), caminho.name))
    st.code(t, language=None)


def _mostrar_arquivo(caminho, rotulo, dpi, max_paginas, texto, zoom):
    if not caminho.is_file():
        st.error("Arquivo nao encontrado no disco: %s" % rotulo)
        st.code(str(caminho), language=None)
        return

    chave = "%s_%d" % (caminho.name, int(caminho.stat().st_mtime))
    ext = caminho.suffix.lower()

    if not texto:
        _corpo_documento(caminho, dpi, max_paginas, chave, ext, zoom)
        return

    sub = st.tabs(["Documento", "Texto do arquivo"])
    with sub[0]:
        _corpo_documento(caminho, dpi, max_paginas, chave, ext, zoom)
    with sub[1]:
        _corpo_texto(caminho, chave)


def mostrar_documentos(remessa, abas=True, colunas=3, zoom=1.0,
                       dpi_base=170, max_paginas=6, texto=True):
    """Documentos originais da remessa.

    remessa     numero da remessa
    abas        True  = uma aba por documento, largura inteira (padrao)
                False = colunas lado a lado
    colunas     so vale quando abas=False
    zoom        1.0 = 700 px; 2.0 = 1400 px, com barras de rolagem
    texto       exibir a aba "Texto do arquivo" nos documentos
    """
    documentos = documentos_da_remessa(remessa)
    if not documentos:
        return

    disponiveis = [d for d in documentos if d["caminho"]]
    ausentes = [d for d in documentos if not d["caminho"]]

    if not disponiveis:
        st.info("Os tres caminhos de documento estao vazios no banco.")
        return

    try:
        z = float(zoom)
    except (TypeError, ValueError):
        z = 1.0
    z = max(ZOOM_MIN, z)

    dpi = int(min(DPI_MAX, dpi_base * z))

    if z > 1.0:
        st.caption(
            "Ampliado %d%% (%d px). Arraste as barras para andar pela "
            "imagem." % (int(round(z * 100)), _largura_px(z))
        )

    st.caption(
        "Selecione o texto arrastando o mouse sobre o documento e copie "
        "com Ctrl+C. Vale para os tres documentos: quando o arquivo e "
        "imagem ou PDF escaneado, o texto vem por OCR."
    )

    if abas:
        titulos = [ABAS.get(d["campo"], d["campo"]) for d in disponiveis]
        for aba, doc in zip(st.tabs(titulos), disponiveis):
            with aba:
                _mostrar_arquivo(
                    Path(doc["caminho"]),
                    ROTULOS.get(doc["campo"], doc["campo"]),
                    dpi, max_paginas, texto, z,
                )
    else:
        n = max(1, min(colunas, len(disponiveis)))
        cols = st.columns(n)
        for i, doc in enumerate(disponiveis):
            with cols[i % n]:
                _mostrar_arquivo(
                    Path(doc["caminho"]),
                    ROTULOS.get(doc["campo"], doc["campo"]),
                    dpi, max_paginas, texto, z,
                )

    if ausentes:
        nomes = ", ".join(ROTULOS.get(d["campo"], d["campo"])
                          for d in ausentes)
        st.caption("Sem vinculo: %s" % nomes)
'''

NL = chr(10)


def linha(c="="):
    print(c * 74)


print()
linha()
print("1. ESTADO")
linha()

if not VIZ.is_file():
    sys.exit("visualizador.py nao encontrado")

atual = VIZ.read_text(encoding="utf-8-sig")
print("  visualizador.py: %d linhas" % len(atual.splitlines()))
for rot, cond in (
    ("v11 (camada de texto)", "color:transparent" in atual),
    ("v12 (OCR nos 3 docs)", "def _ocr(" in atual),
):
    print("  %-26s: %s" % (rot, "sim" if cond else "nao"))

if "def _ocr(" in atual:
    print()
    print("  ja aplicado. Nada a fazer.")
    raise SystemExit(0)

# dependencias do OCR
print()
linha()
print("2. DEPENDENCIAS DO OCR")
linha()
try:
    import pytesseract  # noqa: F401
    print("  pytesseract  : ok")
except Exception as e:
    print("  pytesseract  : AUSENTE (%s)" % type(e).__name__)
    print("    instale com: pip install pytesseract")
    print("    no Windows, o Tesseract tambem precisa estar no PATH")
try:
    from PIL import Image  # noqa: F401
    print("  Pillow       : ok")
except Exception:
    print("  Pillow       : AUSENTE (pip install pillow)")
try:
    import fitz  # noqa: F401
    print("  PyMuPDF      : ok")
except Exception:
    try:
        import pymupdf  # noqa: F401
        print("  PyMuPDF      : ok (pymupdf)")
    except Exception:
        print("  PyMuPDF      : AUSENTE (pip install pymupdf)")

print()
linha()
print("3. VALIDACAO")
linha()

try:
    arv = ast.parse(NOVO)
    print("  sintaxe                     : ok")
except SyntaxError as e:
    print("  sintaxe                     : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

fns = {n.name: n for n in arv.body if isinstance(n, ast.FunctionDef)}
for nome, esperado in (
    ("mostrar_documentos",
     ["remessa", "abas", "colunas", "zoom", "dpi_base", "max_paginas", "texto"]),
    ("_desenhar", ["bruto", "caixas", "origem", "largura", "ext"]),
    ("_ocr", ["bruto"]),
    ("_camada", ["caminho", "mtime", "tamanho"]),
    ("_corpo_documento", ["caminho", "dpi", "max_paginas", "chave", "ext", "zoom"]),
):
    if nome not in fns:
        print("  %-27s: FALTA" % nome)
        raise SystemExit("NAO GRAVADO")
    params = [a.arg for a in fns[nome].args.args]
    ok = params == esperado
    print("  %-27s: %s" % (nome, "ok" if ok else "FALHOU %s" % params))
    if not ok:
        raise SystemExit("NAO GRAVADO")

corpo_cd = ast.get_source_segment(NOVO, fns["_corpo_documento"]) or ""
for rot, cond in (
    ("OCR no PDF sem camada", "_ocr(bruto)" in corpo_cd),
    ("OCR na imagem", "ocr = _ocr(bruto)" in corpo_cd),
    ("fallback simples", "_simples(" in corpo_cd),
    ("texto transparente", "color:transparent" in NOVO),
    ("rolagem no container", "overflow:auto" in NOVO),
    ("escapa HTML", "html.escape" in NOVO),
    ("aviso nos 3 docs", "Vale para os tres documentos" in NOVO),
    ("OCR na aba de texto", "Texto obtido por OCR" in NOVO),
):
    print("  %-27s: %s" % (rot, "ok" if cond else "FALHOU"))
    if not cond:
        raise SystemExit("NAO GRAVADO")

print()
print("  linhas: %d -> %d" % (len(atual.splitlines()), len(NOVO.splitlines())))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python selecao_tres.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = VIZ.with_suffix(".py.bak_v12_%s" % stamp)
shutil.copy2(VIZ, bak)
VIZ.write_text(NOVO, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
