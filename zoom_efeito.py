"""Reescreve visualizador.py para o zoom ter efeito visivel. v9.

CAUSA DO PROBLEMA
  versao atual, linha 116:
      st.image(dados, use_container_width=True)
  use_container_width obriga a imagem a ocupar a largura da coluna.
  Subir o DPI deixa a imagem mais nitida, mas o Streamlit reescala para
  caber: o tamanho na tela nao muda. Por isso o seletor parecia inerte.

CORRECAO
  zoom = 1.0  -> use_container_width (encaixa, comportamento antigo)
  zoom > 1.0  -> width = 900 * zoom em pixels, criando rolagem
                 horizontal e permitindo ler valor, CNPJ e data

O DPI continua multiplicando (linha do dpi), para a imagem ampliada nao
ficar borrada. O cache nao muda: dpi ja estava na chave de _paginas.

COMPATIBILIDADE
  mostrar_documentos(remessa, abas, colunas, zoom, dpi_base, max_paginas,
  texto) mantem a mesma assinatura. main.py e tela_revisar.py seguem
  funcionando sem alteracao.

USO
  python zoom_efeito.py            # mostra, nao grava
  python zoom_efeito.py --aplicar  # grava, com backup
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
ALVO = Path("visualizador.py")

NOVO = '''"""Visualizacao dos documentos originais de uma remessa. v9.

MUDOU NA v9
  O zoom passou a ter efeito VISIVEL.

  Antes, _imagem() chamava st.image(..., use_container_width=True). Isso
  obriga a imagem a ocupar exatamente a largura da coluna: aumentar o DPI
  so mudava a nitidez, nunca o tamanho na tela. Era por isso que trocar o
  zoom parecia nao fazer nada.

  Agora:
      zoom = 1.0  -> encaixa na largura (igual antes)
      zoom > 1.0  -> largura fixa em pixels (900 * zoom), com rolagem
                     horizontal, para ler valor, CNPJ e data no detalhe

  O DPI continua multiplicando, para a imagem ampliada nao ficar borrada.

MANTIDO DA v8
  Cada documento tem duas abas internas:
      [ Documento ]  [ Texto do arquivo ]

  Estrutura na tela:
      [ Guia ] [ Jadlog ] [ Cliente ]
          [ Documento ] [ Texto do arquivo ]
              imagem + Baixar

NAO MUDA
  main.py, tela_revisar.py, banco, pipeline, export, conciliacao.

USO
    mostrar_documentos(remessa)                  # abas, encaixa na largura
    mostrar_documentos(remessa, zoom=2.0)        # ampliado 2x
    mostrar_documentos(remessa, abas=False, colunas=2)
"""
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

# Largura de referencia em pixels para o zoom ampliado.
# 900 cabe em quase qualquer tela; a partir de 1.5x a imagem passa da
# coluna e o navegador cria rolagem horizontal.
LARGURA_BASE_PX = 900

ZOOM_MIN = 0.5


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
    """Largura em pixels quando o zoom amplia. None = encaixar na coluna."""
    try:
        z = float(zoom)
    except (TypeError, ValueError):
        return None
    if z <= 1.0:
        return None
    return int(LARGURA_BASE_PX * z)


def _imagem(dados, zoom=1.0):
    """Desenha a imagem; amplia de verdade quando zoom > 1."""
    largura = _largura_px(zoom)
    if largura:
        st.image(dados, width=largura)
        return
    try:
        st.image(dados, use_container_width=True)
    except TypeError:
        st.image(dados, use_column_width=True)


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
    zoom        1.0 encaixa na largura; acima disso amplia em pixels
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

    dpi = int(dpi_base * z)

    largura = _largura_px(z)
    if largura:
        st.caption(
            "Ampliado %d%% (%d px). Role a tela na horizontal para ver o "
            "restante da imagem." % (int(round(z * 100)), largura)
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

print("=" * 74)
print("1. ESTADO ATUAL")
print("=" * 74)

if not ALVO.is_file():
    print("  visualizador.py nao encontrado. Nada a fazer.")
    raise SystemExit(1)

antigo = ALVO.read_text(encoding="utf-8-sig")
linhas = antigo.splitlines()
print("  visualizador.py: %d linhas" % len(linhas))

causa = None
for k, l in enumerate(linhas, 1):
    if "st.image(" in l:
        print("  %4d | %s" % (k, l.strip()[:76]))
        if "use_container_width" in l:
            causa = k

if causa:
    print()
    print("  causa: use_container_width na linha %d forcava o encaixe" % causa)
else:
    print()
    print("  aviso: use_container_width nao encontrado no st.image")

if "LARGURA_BASE_PX" in antigo:
    print()
    print("  ja aplicado (LARGURA_BASE_PX presente). Nada a fazer.")
    raise SystemExit(0)

print()
print("=" * 74)
print("2. NOVO (resumo das mudancas)")
print("=" * 74)
for l in NOVO.splitlines():
    s = l.strip()
    if (s.startswith("def _largura_px") or s.startswith("def _imagem")
            or "width=largura" in s or "LARGURA_BASE_PX =" in s
            or s.startswith("def _corpo_documento")
            or s.startswith("def _mostrar_arquivo")
            or s.startswith("def mostrar_documentos")):
        print("  | " + s[:88])

print()
print("  linhas: %d -> %d" % (len(linhas), len(NOVO.splitlines())))

print()
print("=" * 74)
print("3. VALIDACAO")
print("=" * 74)

try:
    arvore = ast.parse(NOVO)
    print("  sintaxe                  : ok")
except SyntaxError as e:
    print("  sintaxe                  : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

fns = {n.name: n for n in arvore.body if isinstance(n, ast.FunctionDef)}

for nome, esperado in (
    ("mostrar_documentos",
     ["remessa", "abas", "colunas", "zoom", "dpi_base", "max_paginas", "texto"]),
    ("_imagem", ["dados", "zoom"]),
    ("_corpo_documento", ["caminho", "dpi", "max_paginas", "chave", "ext", "zoom"]),
    ("_mostrar_arquivo", ["caminho", "rotulo", "dpi", "max_paginas", "texto", "zoom"]),
):
    if nome not in fns:
        print("  %-22s: FALTA" % nome)
        raise SystemExit("NAO GRAVADO")
    params = [a.arg for a in fns[nome].args.args]
    ok = params == esperado
    print("  %-22s: %s" % (nome, "ok" if ok else "FALHOU %s" % params))
    if not ok:
        raise SystemExit("NAO GRAVADO")

corpo_img = ast.get_source_segment(NOVO, fns["_imagem"]) or ""
checagens = [
    ("_imagem usa width=largura", "width=largura" in corpo_img),
    ("_imagem mantem fallback", "use_container_width=True" in corpo_img),
    ("largura base definida", "LARGURA_BASE_PX = 900" in NOVO),
    ("_paginas com dpi na chave", "_paginas(caminho, mtime, tamanho, dpi)" in NOVO),
    ("aviso de rolagem", "Role a tela na horizontal" in NOVO),
    ("zoom >= ZOOM_MIN", "max(ZOOM_MIN, z)" in NOVO),
]
for rot, ok in checagens:
    print("  %-22s: %s" % (rot, "ok" if ok else "FALHOU"))
    if not ok:
        raise SystemExit("NAO GRAVADO")

# ordem: zoom precisa chegar ate _imagem
corpo_cd = ast.get_source_segment(NOVO, fns["_corpo_documento"]) or ""
print("  %-22s: %s" % ("zoom chega em _imagem",
                       "ok" if "_imagem(paginas[0], zoom)" in corpo_cd else "FALHOU"))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python zoom_efeito.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_v9_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(NOVO, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
