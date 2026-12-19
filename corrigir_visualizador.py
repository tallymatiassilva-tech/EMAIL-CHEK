"""Corrige o visualizador e garante o bloco no main.py. v6

O ERRO
  A v4/v5 chamava database.consultar(), que nao existe neste projeto.
  "modulo 'database' nao possui atributo 'consultar'".

A CORRECAO
  _registro() tenta, nesta ordem:
    1. db.cursor()          -> padrao do pipeline.py
    2. db.buscar_por_remessa -> uma remessa, devolve dict
    3. db.consultar         -> se existir em versao futura

O QUE NAO MUDA
  Layout. Nenhum widget novo, nenhum removido. O visualizador aparece
  acima do bloco "Texto dos PDFs" e o resto da tela fica identico.

USO
  python corrigir_visualizador.py            # so diagnostica
  python corrigir_visualizador.py --aplicar  # grava, com backup
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
VIS = Path("visualizador.py")
MAIN = Path("main.py")

VISUALIZADOR = r'''"""Visualizacao dos documentos originais de uma remessa.

O QUE E
  Exibicao apenas.
  - Le os tres caminhos da remessa do banco.
  - PDF: cada pagina vira PNG com PyMuPDF e aparece na tela.
  - Texto: lido do proprio arquivo, em bloco copiavel.
  - Imagem (.png/.jpg): exibe direto.
  - Arquivo ausente: aviso, nao excecao.
  - Botao de download por documento.

O QUE NAO FAZ
  Nao grava no banco. Nao altera pipeline, export, conciliacao ou
  layout da tela.

ACESSO AO BANCO
  database.consultar nao existe neste projeto. O padrao comprovado
  no pipeline.py e "with db.cursor() as cur", com fallback para
  db.buscar_por_remessa (uma remessa).
"""
from pathlib import Path

import streamlit as st

EXT_IMAGEM = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}

ROTULOS = {
    "caminho_guia": "Guia",
    "caminho_comp_jadlog": "Comprovante Jadlog",
    "caminho_comp_cliente": "Comprovante do cliente",
}

LIMITE_DOWNLOAD_MB = 20


def _fitz():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


def _registro(remessa):
    """Linha da remessa no banco, como dict, ou None.

    Tenta as tres APIs conhecidas, na ordem em que existem de fato.
    """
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


def _imagem(dados):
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
    return "\n".join(partes).strip()


def _botao_download(caminho):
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
        key="dl_%s_%d" % (caminho.name, int(caminho.stat().st_mtime)),
    )


def _mostrar_pdf(caminho, dpi, max_paginas):
    stt = caminho.stat()
    paginas = _paginas(str(caminho), stt.st_mtime, stt.st_size, dpi)
    if not paginas:
        st.info("PDF sem pagina legivel.")
        return
    total = len(paginas)
    if total == 1:
        _imagem(paginas[0])
        return
    escolha = st.selectbox(
        "Pagina",
        options=list(range(1, min(total, max_paginas) + 1)),
        format_func=lambda n: "Pagina %d de %d" % (n, total),
        key="pg_%s_%d" % (caminho.name, int(stt.st_mtime)),
    )
    _imagem(paginas[escolha - 1])
    if total > max_paginas:
        st.caption("PDF com %d paginas. Mostrando as %d primeiras."
                   % (total, max_paginas))


def _mostrar_arquivo(caminho, rotulo, dpi, max_paginas, texto):
    st.markdown("**%s**" % rotulo)

    if not caminho.is_file():
        st.error("Arquivo nao encontrado no disco.")
        st.code(str(caminho), language=None)
        return

    st.caption("%s  |  %.2f MB" % (caminho.name,
                                   caminho.stat().st_size / (1024 * 1024)))
    ext = caminho.suffix.lower()
    try:
        if ext == ".pdf":
            _mostrar_pdf(caminho, dpi, max_paginas)
        elif ext in EXT_IMAGEM:
            _imagem(str(caminho))
        else:
            st.info("Formato nao renderizavel: %s" % ext)
    except Exception as e:
        st.warning("Falha ao renderizar: %s" % e)

    if texto and ext == ".pdf":
        try:
            stt = caminho.stat()
            t = _texto(str(caminho), stt.st_mtime, stt.st_size)
            if t:
                st.caption("Texto do arquivo (%d caracteres)" % len(t))
                st.code(t, language=None)
            else:
                st.caption("PDF sem camada de texto (escaneado).")
        except Exception as e:
            st.caption("Texto nao disponivel: %s" % e)

    _botao_download(caminho)


def mostrar_documentos(remessa, colunas=3, zoom=1.0, dpi_base=140,
                       max_paginas=4, texto=True):
    """Documentos originais da remessa."""
    documentos = documentos_da_remessa(remessa)
    if not documentos:
        return

    disponiveis = [d for d in documentos if d["caminho"]]
    ausentes = [d for d in documentos if not d["caminho"]]

    if not disponiveis:
        st.info("Os tres caminhos de documento estao vazios no banco.")
        return

    dpi = int(dpi_base * max(0.5, zoom))
    n = max(1, min(colunas, len(disponiveis)))
    cols = st.columns(n)
    for i, doc in enumerate(disponiveis):
        with cols[i % n]:
            _mostrar_arquivo(
                Path(doc["caminho"]),
                ROTULOS.get(doc["campo"], doc["campo"]),
                dpi, max_paginas, texto,
            )

    if ausentes:
        nomes = ", ".join(ROTULOS.get(d["campo"], d["campo"])
                          for d in ausentes)
        st.caption("Sem vinculo: %s" % nomes)
'''

BLOCO = [
    "# Documentos originais: confere o campo contra o PDF sem sair da tela.",
    "try:",
    "    from visualizador import mostrar_documentos",
    "",
    "    mostrar_documentos(remessa, colunas=1, zoom=1.0)",
    "except Exception as _e:",
    '    st.warning("Visualizador indisponivel: %s" % _e)',
    "",
]

print("=" * 78)
print("1. ESTADO DOS ARQUIVOS")
print("=" * 78)
for p in (VIS, MAIN):
    if p.is_file():
        stt = p.stat()
        print("  %-18s %6d bytes  %s" % (
            p.name, stt.st_size,
            datetime.fromtimestamp(stt.st_mtime).strftime("%d/%m %H:%M")))
    else:
        print("  %-18s AUSENTE" % p.name)

if VIS.is_file():
    t = VIS.read_text(encoding="utf-8-sig")
    print()
    print("  visualizador.py usa database.consultar direto : %s"
          % ("SIM  <- causa do erro" if "db.consultar(sql" in t else "nao"))

if not MAIN.is_file():
    sys.exit("main.py nao encontrado")

original = MAIN.read_text(encoding="utf-8-sig")
linhas = original.splitlines()
tem_bloco = "mostrar_documentos(" in original

print()
print("=" * 78)
print("2. BLOCO NO main.py")
print("=" * 78)
print("  presente: %s" % ("SIM" if tem_bloco else "NAO"))
if tem_bloco:
    for k, l in enumerate(linhas):
        if "mostrar_documentos" in l:
            print("  %4d | %s" % (k + 1, l.strip()[:80]))

novo_main = original
if not tem_bloco:
    ini = next((k for k, l in enumerate(linhas)
                if re.match(r"^def _detalhe\(", l)), None)
    alvo = None
    if ini is not None:
        fim = next((k for k in range(ini + 1, len(linhas))
                    if re.match(r"^def ", linhas[k])), len(linhas))
        alvo = next((k for k in range(ini, fim)
                     if "_texto_pdfs(remessa)" in linhas[k]), None)
    if alvo is None:
        print()
        print("  !! _detalhe ou a chamada _texto_pdfs nao encontrada.")
        print("  Me mande a saida acima e eu ajusto a ancora.")
    else:
        ind = " " * (len(linhas[alvo]) - len(linhas[alvo].lstrip()))
        bloco = [ind + b for b in BLOCO]
        novo_main = "\n".join(linhas[:alvo] + bloco + linhas[alvo:])
        if original.endswith("\n"):
            novo_main += "\n"
        print()
        print("  sera inserido antes da linha %d: %s"
              % (alvo + 1, linhas[alvo].strip()[:70]))
        print()
        for k in range(alvo, min(len(linhas), alvo + len(bloco) + 3)):
            mark = "   "
            print("  %s%4d | %s" % (mark, k + 1, linhas[k][:84]))
        print("  ---")
        for b in bloco[:4]:
            print("  +    | %s" % b[:84])

if not APLICAR:
    print()
    print("=" * 78)
    print("  Nada gravado. Para aplicar:")
    print("    python corrigir_visualizador.py --aplicar")
    print()
    print("  Depois reinicie o servidor:  Ctrl+C  e  streamlit run main.py")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

if VIS.is_file():
    shutil.copy2(VIS, VIS.with_suffix(".py.bak_%s" % stamp))
VIS.write_text(VISUALIZADOR, encoding="utf-8")
print()
print("  visualizador.py  gravado (v6)")

if novo_main != original:
    shutil.copy2(MAIN, MAIN.with_suffix(".py.bak_%s" % stamp))
    MAIN.write_text(novo_main, encoding="utf-8")
    print("  main.py          gravado (bloco inserido)")
else:
    print("  main.py          mantido (bloco ja estava no lugar)")

print()
print("=" * 78)
print("  REINICIE:  Ctrl+C  e  streamlit run main.py")
print("=" * 78)
