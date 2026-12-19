"""visualizador.py v11: selecionar e copiar texto direto na imagem.

O QUE MUDA
  Cada linha de texto do PDF passa a ser desenhada sobre a imagem, em
  cor transparente, na posicao exata do documento. Arrastar o mouse
  seleciona, Ctrl+C copia. Igual ao leitor de PDF do navegador.

  Tecnicamente: um div position:relative com a <img> e, por cima, um
  <span> absolutamente posicionado por linha, com color:transparent.
  A imagem da o visual; os spans dao a selecao.

MANTIDO DA v10
  Zoom com rolagem real: a imagem ampliada fica num div com overflow:auto,
  que cria barra horizontal e vertical. st.image nao serve, porque corta
  o excedente em vez de rolar.

MANTIDO DA v8
  Abas por documento, aba "Texto do arquivo", botao de download, aviso de
  arquivo ausente. mostrar_documentos mantem a assinatura.

LIMITE
  So seleciona PDF com camada de texto. Digitalizado sem OCR nao tem
  texto: a imagem aparece normal e a aba de texto avisa.

USO
  python selecao_texto.py            # mostra
  python selecao_texto.py --aplicar  # grava, com backup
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
MAIN = Path("main.py")

NOVO = '''"""Visualizacao dos documentos originais de uma remessa. v11.

MUDOU NA v11
  SELECIONAR E COPIAR TEXTO DIRETO SOBRE A IMAGEM.
  Cada linha de texto do PDF e desenhada sobre a imagem, em cor
  transparente, na posicao exata do documento. Arraste o mouse sobre o
  documento e use Ctrl+C: o texto sai igual ao do PDF.
  E o mesmo mecanismo do leitor de PDF do navegador.

MUDOU NA v10
  O zoom passou a ter efeito visivel, com rolagem de verdade. A imagem
  ampliada sai do st.image e entra num div com overflow:auto, que cria
  barra horizontal e vertical.

MANTIDO DA v8
  Uma aba por documento, aba "Texto do arquivo", botao de download e
  aviso de arquivo ausente. A assinatura nao muda.

LIMITE
  A selecao depende da camada de texto do PDF. Digitalizado sem OCR nao
  tem texto para selecionar: a imagem aparece normal.

USO
    mostrar_documentos(remessa)
    mostrar_documentos(remessa, zoom=2.0)
"""
import base64
import html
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


def _desenhar_com_texto(bruto, pagina, largura, ext):
    """Imagem com as linhas de texto por cima, transparentes e selecionaveis."""
    b64 = base64.b64encode(bruto).decode("ascii")
    base = float(pagina.get("w") or 0) or 1.0
    escala = largura / base

    partes = []
    for x0, y0, x1, y1, txt in pagina.get("linhas", [])[:MAX_LINHAS_CAMADA]:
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


def _imagem(dados, zoom=1.0, pagina=None):
    """Desenha o documento. Com camada de texto, permite selecionar."""
    largura = _largura_px(zoom)

    if pagina and pagina.get("linhas"):
        bruto = _bytes_imagem(dados)
        if bruto is not None:
            _desenhar_com_texto(bruto, pagina, largura, _ext_imagem(dados))
            return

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
    """Caixa de cada linha de texto, por pagina.

    E o que torna a selecao possivel: cada linha vira um span transparente
    na posicao exata do PDF.
    """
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
    try:
        if ext == ".pdf":
            stt = caminho.stat()
            paginas = _paginas(str(caminho), stt.st_mtime, stt.st_size, dpi)
            camada = []
            try:
                camada = _camada(str(caminho), stt.st_mtime, stt.st_size)
            except Exception as e:
                st.caption("Selecao de texto indisponivel: %s" % e)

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

            pagina = camada[indice] if indice < len(camada) else None
            _imagem(paginas[indice], zoom, pagina)
        elif ext in EXT_IMAGEM:
            _imagem(str(caminho), zoom)
        else:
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
        st.info("PDF sem camada de texto (escaneado). "
                "O texto so existe apos OCR.")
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

    if not (texto and ext == ".pdf"):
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
    texto       exibir a aba "Texto do arquivo" nos PDFs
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
    largura = _largura_px(z)

    if z > 1.0:
        st.caption(
            "Ampliado %d%% (%d px). Arraste as barras para andar pela "
            "imagem." % (int(round(z * 100)), largura)
        )

    st.caption(
        "Selecione o texto arrastando o mouse sobre o documento e copie "
        "com Ctrl+C. Funciona em PDF com camada de texto."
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
    ("v10 aplicado (overflow:auto)", "overflow:auto" in atual),
    ("ja tem camada de texto", "color:transparent" in atual),
):
    print("  %-30s: %s" % (rot, "sim" if cond else "nao"))

if "color:transparent" in atual:
    print()
    print("  ja aplicado. Nada a fazer em visualizador.py.")
    viz_ok = False
else:
    viz_ok = True

if MAIN.is_file():
    m = MAIN.read_text(encoding="utf-8-sig")
    tem_botoes = "zoom_docs_valor" in m
    print("  %-30s: %s" % ("main.py com botoes de zoom",
                           "sim" if tem_botoes else "NAO"))

print()
linha()
print("2. NOVO")
linha()
for l in NOVO.splitlines():
    s = l.strip()
    if (s.startswith("def _desenhar_com_texto") or s.startswith("def _camada")
            or s.startswith("def _imagem") or "color:transparent" in s
            or s.startswith("def mostrar_documentos")):
        print("  | " + s[:88])
print()
print("  linhas: %d -> %d" % (len(atual.splitlines()), len(NOVO.splitlines())))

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
    ("_imagem", ["dados", "zoom", "pagina"]),
    ("_desenhar_com_texto", ["bruto", "pagina", "largura", "ext"]),
    ("_camada", ["caminho", "mtime", "tamanho"]),
):
    if nome not in fns:
        print("  %-27s: FALTA" % nome)
        raise SystemExit("NAO GRAVADO")
    params = [a.arg for a in fns[nome].args.args]
    ok = params == esperado
    print("  %-27s: %s" % (nome, "ok" if ok else "FALHOU %s" % params))
    if not ok:
        raise SystemExit("NAO GRAVADO")

corpo = ast.get_source_segment(NOVO, fns["_desenhar_com_texto"]) or ""
for rot, cond in (
    ("span absoluto", "position:absolute" in corpo),
    ("texto transparente", "color:transparent" in corpo),
    ("selecionavel", "user-select:text" in corpo),
    ("html escapado", "html.escape" in corpo),
    ("rolagem no container", "overflow:auto" in NOVO),
    ("camada chamada no corpo", "_camada(str(caminho)" in NOVO),
    ("pagina passada a _imagem", "_imagem(paginas[indice], zoom, pagina)" in NOVO),
):
    print("  %-27s: %s" % (rot, "ok" if cond else "FALHOU"))
    if not cond:
        raise SystemExit("NAO GRAVADO")

if not viz_ok:
    print()
    print("Nada a gravar.")
    raise SystemExit(0)

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python selecao_texto.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = VIZ.with_suffix(".py.bak_v11_%s" % stamp)
shutil.copy2(VIZ, bak)
VIZ.write_text(NOVO, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
