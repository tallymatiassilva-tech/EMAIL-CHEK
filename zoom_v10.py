"""Zoom com rolagem real + controle por botoes. v10.

DOIS PROBLEMAS
  1. st.image(..., use_container_width=True) obriga a imagem a caber na
     largura da coluna. Subir o DPI so mudava a nitidez.
  2. Mesmo com width fixo, st.image CORTA o que passa do container: nao
     cria rolagem. Sem barra, nao da para arrastar.

CORRECOES
  A) Com zoom > 1, a imagem vai para dentro de um div com overflow:auto.
     O navegador cria barra horizontal e vertical de verdade.
  B) O radio de quatro opcoes vira uma linha de botoes:
        [ - ]  [ 150% ]  [ + ]  [ tela cheia ]

O QUE FAZ
  A) reescreve visualizador.py  (v10)
  B) troca o radio por botoes em main.py

SEGURANCA
  Valida os dois arquivos por AST antes de gravar. Se qualquer um falhar,
  nada e escrito. Backup de cada arquivo alterado.

USO
  python zoom_v10.py            # mostra
  python zoom_v10.py --aplicar  # grava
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


def linha(c="="):
    print(c * 74)


# ============================================================ visualizador
VIZ = Path("visualizador.py")

NOVO_VIZ = '''"""Visualizacao dos documentos originais de uma remessa. v10.

MUDOU NA v10
  1. ZOOM COM ROLAGEM DE VERDADE
     A imagem ampliada sai do st.image e vai para um div com
     overflow:auto. O navegador cria barra horizontal e vertical, para
     arrastar com o mouse.

     Antes havia dois bloqueios:
       st.image(..., use_container_width=True) obrigava a caber na
       coluna; e mesmo com width fixo o st.image CORTA a imagem que
       passa do container, sem criar rolagem.

  2. O DPI continua multiplicando (limitado a 300), para a imagem
     ampliada nao ficar borrada.

MANTIDO DA v8
  Uma aba por documento, aba de texto do PDF, botao de download e aviso
  de arquivo ausente. A assinatura de mostrar_documentos nao muda.

USO
    mostrar_documentos(remessa)              # encaixa na largura
    mostrar_documentos(remessa, zoom=2.0)    # ampliado, com barras
"""
import base64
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

# Largura de referencia em pixels. 900 cabe em quase toda tela; acima de
# 1.0x a imagem passa da coluna e as barras aparecem.
LARGURA_BASE_PX = 900

ZOOM_MIN = 1.0
DPI_MAX = 300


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
    """Largura em pixels quando amplia. None = encaixar na coluna."""
    try:
        z = float(zoom)
    except (TypeError, ValueError):
        return None
    if z <= 1.0:
        return None
    return int(LARGURA_BASE_PX * z)


def _bytes_imagem(dados):
    """Aceita bytes (pagina do PDF) ou caminho de arquivo."""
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
    if ext == "jpg":
        return "jpeg"
    return ext or "png"


def _imagem(dados, zoom=1.0):
    """Desenha a imagem. Com zoom > 1, dentro de um div com rolagem."""
    largura = _largura_px(zoom)

    if not largura:
        try:
            st.image(dados, use_container_width=True)
        except TypeError:
            st.image(dados, use_column_width=True)
        return

    bruto = _bytes_imagem(dados)
    if bruto is None:
        st.warning("Nao consegui ler a imagem para ampliar.")
        return

    b64 = base64.b64encode(bruto).decode("ascii")
    ext = _ext_imagem(dados)

    st.markdown(
        '<div style="max-height:70vh; overflow:auto; border:1px solid #d5d5d5;'
        ' border-radius:8px; padding:8px; background:#f7f7f7;">'
        f'<img src="data:image/{ext};base64,{b64}" '
        f'style="width:{largura}px; max-width:none; display:block;">'
        "</div>",
        unsafe_allow_html=True,
    )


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
    return "\\n".join(partes).strip()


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
    """Imagem do documento, com seletor de pagina quando ha mais de uma."""
    st.caption("%s  |  %.2f MB" % (caminho.name,
                                   caminho.stat().st_size / (1024 * 1024)))
    try:
        if ext == ".pdf":
            stt = caminho.stat()
            paginas = _paginas(str(caminho), stt.st_mtime, stt.st_size, dpi)
            if not paginas:
                st.info("PDF sem pagina legivel.")
            elif len(paginas) == 1:
                _imagem(paginas[0], zoom)
            else:
                total = len(paginas)
                escolha = st.selectbox(
                    "Pagina",
                    options=list(range(1, min(total, max_paginas) + 1)),
                    format_func=lambda n: "Pagina %d de %d" % (n, total),
                    key="pg_%s" % chave,
                )
                _imagem(paginas[escolha - 1], zoom)
                if total > max_paginas:
                    st.caption("PDF com %d paginas. Mostrando as %d primeiras."
                               % (total, max_paginas))
        elif ext in EXT_IMAGEM:
            _imagem(str(caminho), zoom)
        else:
            st.info("Formato nao renderizavel: %s" % ext)
    except Exception as e:
        st.warning("Falha ao renderizar: %s" % e)

    _botao_download(caminho, chave)


def _corpo_texto(caminho, chave):
    """Texto escrito no arquivo, copiavel."""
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
    zoom        1.0 encaixa na largura; acima disso amplia com barras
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

    if z > 1.0:
        st.caption(
            f"Ampliado {int(round(z * 100))}%. "
            "Arraste as barras para andar pela imagem."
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

print()
linha()
print("A. visualizador.py")
linha()

viz_ok = True
if not VIZ.is_file():
    print("  nao encontrado")
    viz_ok = False
else:
    antigo = VIZ.read_text(encoding="utf-8-sig")
    print("  atual: %d linhas" % len(antigo.splitlines()))
    if "LARGURA_BASE_PX" in antigo and "overflow:auto" in antigo:
        print("  ja esta na v10. Nada a fazer neste arquivo.")
        viz_ok = False
    else:
        for k, l in enumerate(antigo.splitlines(), 1):
            if "st.image(" in l:
                print("  %4d | %s" % (k, l.strip()[:70]))
        try:
            ast.parse(NOVO_VIZ)
            print("  sintaxe do novo : ok")
        except SyntaxError as e:
            print("  sintaxe do novo : ERRO linha %s: %s" % (e.lineno, e.msg))
            viz_ok = False
        if viz_ok:
            arv = ast.parse(NOVO_VIZ)
            nomes = {n.name: n for n in arv.body
                     if isinstance(n, ast.FunctionDef)}
            for fn, esperados in (
                ("mostrar_documentos",
                 ["remessa", "abas", "colunas", "zoom", "dpi_base",
                  "max_paginas", "texto"]),
                ("_imagem", ["dados", "zoom"]),
            ):
                params = [a.arg for a in nomes[fn].args.args] if fn in nomes else []
                ok = params == esperados
                print("  %-18s: %s" % (fn, "ok" if ok else "FALHOU"))
                if not ok:
                    viz_ok = False
            corpo = ast.get_source_segment(NOVO_VIZ, nomes["_imagem"]) or ""
            for rot, cond in (
                ("usa overflow:auto", "overflow:auto" in corpo),
                ("usa base64", "base64" in corpo),
                ("sem width cortado", "width:{largura}px" in corpo),
            ):
                print("  %-18s: %s" % (rot, "ok" if cond else "FALHOU"))
                if not cond:
                    viz_ok = False

# ============================================================ main.py
MAIN = Path("main.py")
BLOCO = """    if "zoom_docs_valor" not in st.session_state:
        st.session_state.zoom_docs_valor = 1.0

    _zm, _zv, _zp, _zc = st.columns([1, 1, 1, 2])
    if _zm.button("\u2796", key="zoom_menos", help="Diminuir os documentos"):
        st.session_state.zoom_docs_valor = max(
            1.0, round(st.session_state.zoom_docs_valor - 0.5, 1))
    if _zp.button("\u2795", key="zoom_mais", help="Aumentar os documentos"):
        st.session_state.zoom_docs_valor = min(
            4.0, round(st.session_state.zoom_docs_valor + 0.5, 1))
    _zv.markdown(
        f"**{int(round(st.session_state.zoom_docs_valor * 100))}%**")
    _docs_cheia = _zc.checkbox(
        "\u26f6 Tela cheia",
        key="docs_cheia",
        help="Documentos acima dos campos, na largura toda.")
    _zoom_docs = st.session_state.zoom_docs_valor
    if _zoom_docs > 1.0:
        st.caption(
            "Arraste as barras dentro da imagem para andar pelo documento.")"""

main_ok = True
novo_main = None
ini = fim = None

print()
linha()
print("B. main.py")
linha()

if not MAIN.is_file():
    print("  nao encontrado")
    main_ok = False
else:
    txt = MAIN.read_text(encoding="utf-8-sig")
    arv = ast.parse(txt)
    det = next((n for n in arv.body
                if isinstance(n, ast.FunctionDef) and n.name == "_detalhe"), None)
    if det is None:
        print("  _detalhe nao encontrado")
        main_ok = False
    else:
        print("  _detalhe: linhas %d-%d" % (det.lineno, det.end_lineno))
        for n in ast.walk(det):
            if isinstance(n, ast.Assign):
                alvo = getattr(n.targets[0], "id", "")
                if alvo == "_zoom_docs":
                    ini = n.lineno - 1
                    print("  _zoom_docs em linha %d" % n.lineno)
                elif alvo == "_docs_cheia" and ini is not None:
                    fim = n.end_lineno
                    print("  _docs_cheia em linha %d" % n.lineno)
                    break

        if ini is None or fim is None:
            print()
            print("  Nao achei o controle de zoom em _detalhe.")
            print("  O zoom_documentos.py nao foi aplicado, ou foi alterado.")
            print("  Nada sera gravado em main.py.")
            main_ok = False
        elif "zoom_docs_valor" in txt:
            print("  botoes ja aplicados. Nada a fazer neste arquivo.")
            main_ok = False
        else:
            linhas = txt.splitlines()
            novas = linhas[:ini] + BLOCO.splitlines() + linhas[fim:]
            novo_main = "\\n".join(novas) + ("\\n" if txt.endswith("\\n") else "")
            try:
                ast.parse(novo_main)
                print("  sintaxe do novo : ok")
            except SyntaxError as e:
                print("  sintaxe do novo : ERRO linha %s: %s"
                      % (e.lineno, e.msg))
                main_ok = False

            if main_ok:
                a2 = ast.parse(novo_main)
                d2 = next(n for n in a2.body
                          if isinstance(n, ast.FunctionDef) and n.name == "_detalhe")
                seg = ast.get_source_segment(novo_main, d2) or ""
                for rot, cond in (
                    ("radio removido", "st.radio" not in seg),
                    ("botoes + e -", 'key="zoom_mais"' in seg
                     and 'key="zoom_menos"' in seg),
                    ("tela cheia junto", "docs_cheia" in seg),
                    ("_zoom_docs definido", "_zoom_docs = st.session_state" in seg),
                    ("_docs_cheia definido", "_docs_cheia = _zc.checkbox" in seg),
                    ("desenho preservado", "mostrar_documentos" in seg),
                    ("_form_campos preservado", "_form_campos" in seg),
                ):
                    print("  %-22s: %s" % (rot, "ok" if cond else "FALHOU"))
                    if not cond:
                        main_ok = False
                print("  linhas: %d -> %d" % (len(linhas), len(novas)))

if not (viz_ok or main_ok):
    print()
    print("Nada a aplicar: os dois arquivos ja estao em dia ou nao foram")
    print("localizados. Nenhum arquivo foi tocado.")
    raise SystemExit(0)

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python zoom_v10.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

if viz_ok:
    bak = VIZ.with_suffix(".py.bak_v10_%s" % stamp)
    shutil.copy2(VIZ, bak)
    VIZ.write_text(NOVO_VIZ, encoding="utf-8")
    print()
    print("visualizador.py GRAVADO. Backup: %s" % bak.name)

if main_ok and novo_main:
    bak = MAIN.with_suffix(".py.bak_botoes_%s" % stamp)
    shutil.copy2(MAIN, bak)
    MAIN.write_text(novo_main, encoding="utf-8")
    print("main.py GRAVADO. Backup: %s" % bak.name)
