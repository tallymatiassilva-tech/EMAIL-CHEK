"""Cria uma tela nova no app a partir de um JSON.

O JSON e a regra: titulo, SQL de origem, filtros, colunas, campos
editaveis e validacoes. O comando gera telas/<id>.py.

USO
  python criar_tela.py telas/baixas.json             # gera
  python criar_tela.py telas/baixas.json --dry-run   # so mostra
  python criar_tela.py telas/baixas.json --ligar     # + ponto de extensao no main.py
  python criar_tela.py --listar                      # telas existentes
  python criar_tela.py --esquema                     # JSON de modelo

SEGURANCA
  - SQL de origem precisa comecar com SELECT.
  - Nome da tabela do formulario precisa ser identificador simples.
  - Valores vao por parametro, nunca interpolados.
  - compile() antes de gravar: modulo invalido nao e escrito.
"""
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

PASTA = Path("telas")
MAIN = Path("main.py")

TIPOS = {"texto", "texto_longo", "numero", "data", "booleano", "selecao"}
OPERADORES = {"contem", "igual", "diferente", "maior", "menor"}
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
TABELA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

MODELO = {
    "id": "baixas",
    "titulo": "Baixas registradas",
    "icone": "✅",
    "ordem": 30,
    "descricao": "Remessas já baixadas no sistema.",
    "chave": "numero_remessa",
    "fonte": {
        "sql": "SELECT * FROM reembolsos ORDER BY numero_remessa",
        "limite": 500
    },
    "filtros": [
        {"campo": "numero_remessa", "operador": "contem", "rotulo": "Remessa"},
        {"campo": "status", "operador": "igual", "rotulo": "Status"}
    ],
    "colunas": ["numero_remessa", "status", "valor_reembolso_cliente",
                "baixa_em", "baixa_protocolo"],
    "formulario": {
        "tabela": "reembolsos",
        "campos": [
            {"campo": "baixa_em", "rotulo": "Data da baixa",
             "tipo": "data", "obrigatorio": True},
            {"campo": "baixa_protocolo", "rotulo": "Protocolo",
             "tipo": "texto", "max": 40},
            {"campo": "baixa_obs", "rotulo": "Observação",
             "tipo": "texto_longo", "max": 300}
        ]
    }
}


def validar(regra):
    erros = []
    for campo in ("id", "titulo", "fonte"):
        if not regra.get(campo):
            erros.append("campo obrigatorio ausente: %s" % campo)

    ident = regra.get("id", "")
    if ident and not ID_RE.match(ident):
        erros.append("id invalido: use minusculas, numeros e _ (2 a 40), "
                     "comecando por letra")

    fonte = regra.get("fonte") or {}
    sql = str(fonte.get("sql") or "").strip()
    if not sql:
        erros.append("fonte.sql ausente")
    elif not re.match(r"^select\b", sql, re.I):
        erros.append("fonte.sql precisa ser um SELECT (somente leitura)")
    elif ";" in sql.rstrip().rstrip(";"):
        erros.append("fonte.sql deve ser um unico comando")

    chave = regra.get("chave", "")
    if chave and not TABELA_RE.match(chave):
        erros.append("chave invalida: %s" % chave)

    for f in regra.get("filtros") or []:
        if not f.get("campo"):
            erros.append("filtro sem campo")
        if f.get("operador") and f["operador"] not in OPERADORES:
            erros.append("operador desconhecido: %s" % f["operador"])

    form = regra.get("formulario")
    if form:
        tabela = form.get("tabela", "")
        if not TABELA_RE.match(tabela):
            erros.append("formulario.tabela invalida: %r" % tabela)
        if not form.get("campos"):
            erros.append("formulario sem campos")
        for c in form.get("campos") or []:
            if not c.get("campo") or not c.get("rotulo"):
                erros.append("campo do formulario sem campo/rotulo")
            if c.get("tipo") and c["tipo"] not in TIPOS:
                erros.append("tipo desconhecido: %s" % c["tipo"])

    return erros


TEMPLATE = '''"""Tela: @@@TITULO@@@

Gerada por criar_tela.py a partir de @@@ORIGEM@@@.
Nao edite a mao: rode o comando de novo com o JSON ajustado.
"""
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

META = @@@META@@@
SQL = """@@@SQL@@@"""
LIMITE = @@@LIMITE@@@
CHAVE = "@@@CHAVE@@@"
TABELA = "@@@TABELA@@@"
CAMPOS = @@@CAMPOS@@@
FILTROS = @@@FILTROS@@@
COLUNAS = @@@COLUNAS@@@

_DERIVADAS = {"baixa", "exportado_em"}


def _caminho_db():
    try:
        import database as db
        for n in ("DB_PATH", "CAMINHO_DB", "db_path", "caminho_db", "ARQUIVO"):
            v = getattr(db, n, None)
            if isinstance(v, (str, Path)) and str(v).strip():
                p = Path(str(v))
                if p.is_file():
                    return p
    except Exception:
        pass
    for padrao in ("*.db", "*.sqlite", "*.sqlite3"):
        achados = sorted(Path(".").glob(padrao),
                         key=lambda p: p.stat().st_size, reverse=True)
        if achados:
            return achados[0]
    raise FileNotFoundError("banco nao encontrado")


def _conectar(leitura=False):
    p = _caminho_db()
    if leitura:
        con = sqlite3.connect("file:%s?mode=ro" % p.as_posix(),
                              uri=True, timeout=15)
    else:
        con = sqlite3.connect(str(p), timeout=15)
    con.row_factory = sqlite3.Row
    return con


def ler():
    con = _conectar(leitura=True)
    try:
        df = pd.read_sql_query(SQL, con)
    finally:
        con.close()
    if LIMITE:
        df = df.head(LIMITE)
    return df


def _txt(v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "nat") else s


def filtrar(df, valores):
    visao = df
    for f in FILTROS:
        bruto = (valores.get(f["campo"]) or "").strip()
        if not bruto or f["campo"] not in visao.columns:
            continue
        col = visao[f["campo"]].astype(str)
        op = f.get("operador") or "contem"
        if op == "contem":
            visao = visao[col.str.contains(bruto, case=False, na=False)]
        elif op == "igual":
            visao = visao[col == bruto]
        elif op == "diferente":
            visao = visao[col != bruto]
        elif op in ("maior", "menor"):
            try:
                alvo = float(bruto.replace(",", "."))
            except ValueError:
                continue
            num = pd.to_numeric(visao[f["campo"]], errors="coerce")
            visao = visao[num > alvo] if op == "maior" else visao[num < alvo]
    return visao


def validar_entrada(spec, bruto):
    problema = None
    tipo = spec.get("tipo") or "texto"
    texto = (bruto or "").strip()

    if not texto:
        if spec.get("obrigatorio"):
            return None, "%s e obrigatorio." % spec["rotulo"]
        return None, None

    maximo = spec.get("max")
    if maximo and len(texto) > int(maximo):
        return None, "%s aceita no maximo %d caracteres." % (spec["rotulo"], maximo)

    if tipo == "numero":
        try:
            return float(texto.replace(".", "").replace(",", ".")), None
        except ValueError:
            return None, "%s precisa ser um numero." % spec["rotulo"]
    if tipo == "booleano":
        return (texto.lower() in ("1", "sim", "true", "s")), None
    if tipo == "data":
        for formato in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, formato).strftime("%Y-%m-%d"), None
            except ValueError:
                continue
        return None, "%s precisa estar em DD/MM/AAAA." % spec["rotulo"]

    padrao = spec.get("regex")
    if padrao and not __import__("re").match(padrao, texto):
        return None, "%s esta em formato invalido." % spec["rotulo"]
    return texto, None


def gravar(chave_valor, valores):
    if not TABELA or not CAMPOS:
        return 0
    conjuntos = [c["campo"] for c in CAMPOS if c["campo"] in valores]
    if not conjuntos:
        return 0
    sql = "UPDATE %s SET %s WHERE %s = ?" % (
        TABELA,
        ", ".join('"%s" = ?' % c for c in conjuntos),
        CHAVE,
    )
    params = [valores[c] for c in conjuntos] + [chave_valor]
    con = _conectar()
    try:
        n = con.execute(sql, params).rowcount
        con.commit()
        return n
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _valor_inicial(row, spec):
    bruto = row.get(spec["campo"])
    if bruto in (None, ""):
        return "" if spec.get("tipo") != "data" else None
    if spec.get("tipo") == "data":
        texto = _txt(bruto)[:10]
        try:
            return datetime.strptime(texto, "%Y-%m-%d").date()
        except ValueError:
            return None
    if spec.get("tipo") == "numero":
        try:
            return float(bruto)
        except (TypeError, ValueError):
            return 0.0
    return _txt(bruto)


def _formulario(remessa, row):
    valores = {}
    erros = []
    with st.form("form_%s_%s" % (META["id"], remessa)):
        for spec in CAMPOS:
            tipo = spec.get("tipo") or "texto"
            chave_widget = "w_%s_%s_%s" % (META["id"], remessa, spec["campo"])
            ajuda = spec.get("ajuda")
            if tipo == "data":
                valores[spec["campo"]] = st.date_input(
                    spec["rotulo"], value=_valor_inicial(row, spec) or date.today(),
                    help=ajuda)
            elif tipo == "texto_longo":
                valores[spec["campo"]] = st.text_area(
                    spec["rotulo"], value=_valor_inicial(row, spec),
                    height=80, help=ajuda)
            elif tipo == "numero":
                valores[spec["campo"]] = st.number_input(
                    spec["rotulo"], value=float(_valor_inicial(row, spec) or 0.0),
                    step=0.01, format="%.2f", help=ajuda)
            elif tipo == "booleano":
                atual = str(row.get(spec["campo"]) or "").strip().lower()
                valores[spec["campo"]] = st.checkbox(
                    spec["rotulo"],
                    value=atual in ("1", "sim", "true", "s"), help=ajuda)
            elif tipo == "selecao":
                opcoes = [o for o in (spec.get("opcoes") or []) if str(o).strip()]
                atual = _txt(row.get(spec["campo"]))
                if opcoes:
                    indice = opcoes.index(atual) if atual in opcoes else 0
                    valores[spec["campo"]] = st.selectbox(
                        spec["rotulo"], opcoes, index=indice, key=chave_widget,
                        help=ajuda)
                else:
                    valores[spec["campo"]] = st.text_input(
                        spec["rotulo"], value=atual, key=chave_widget,
                        help=ajuda)
            else:
                valores[spec["campo"]] = st.text_input(
                    spec["rotulo"], value=_valor_inicial(row, spec),
                    key=chave_widget, help=ajuda)
        enviar = st.form_submit_button("Gravar", type="primary")

    if not enviar:
        return None, None

    limpos = {}
    for spec in CAMPOS:
        bruto = valores.get(spec["campo"])
        if isinstance(bruto, (date, datetime)):
            limpos[spec["campo"]] = bruto.strftime("%Y-%m-%d")
            continue
        if isinstance(bruto, bool):
            limpos[spec["campo"]] = int(bruto)
            continue
        if isinstance(bruto, (int, float)):
            limpos[spec["campo"]] = bruto
            continue
        valor, problema = validar_entrada(spec, str(bruto or ""))
        if problema:
            erros.append(problema)
            continue
        limpos[spec["campo"]] = valor
    return limpos, erros


def render(container=None):
    alvo = container or st
    alvo.subheader(META["titulo"])
    if META.get("descricao"):
        alvo.caption(META["descricao"])

    try:
        df = ler()
    except Exception as e:
        alvo.error("Falha ao ler o banco: %s" % e)
        return

    if df.empty:
        alvo.info("Nenhum registro.")
        return

    filtros = {}
    if FILTROS:
        cols = st.columns(min(len(FILTROS), 4))
        for i, f in enumerate(FILTROS):
            with cols[i % len(cols)]:
                opcoes = None
                if f.get("operador") == "igual" and f["campo"] in df.columns:
                    opcoes = sorted(df[f["campo"]].dropna().astype(str).unique())
                if opcoes:
                    filtros[f["campo"]] = st.selectbox(
                        f["rotulo"], ["Todos"] + list(opcoes),
                        key="flt_%s_%s" % (META["id"], f["campo"]))
                    if filtros[f["campo"]] == "Todos":
                        filtros[f["campo"]] = ""
                else:
                    filtros[f["campo"]] = st.text_input(
                        f["rotulo"], key="flt_%s_%s" % (META["id"], f["campo"]))

    visao = filtrar(df, filtros)
    alvo.caption("%d de %d registros" % (len(visao), len(df)))

    colunas = [c for c in COLUNAS if c in visao.columns] or list(visao.columns)
    st.dataframe(visao[colunas], use_container_width=True, hide_index=True,
                 height=380)

    if not CAMPOS or not CHAVE or CHAVE not in visao.columns:
        return
    if visao.empty:
        return

    alvo.divider()
    alvo.markdown("**Editar registro**")
    rotulos = {str(r): str(r) for r in visao[CHAVE]}
    escolhido = alvo.selectbox("Registro", list(rotulos), key="sel_%s" % META["id"])
    linha = visao[visao[CHAVE].astype(str) == escolhido].iloc[0].to_dict()

    valores, erros = _formulario(escolhido, linha)
    if valores is None:
        return

    for e in erros:
        alvo.error(e)
    if erros:
        return

    if not valores:
        alvo.info("Nada para gravar.")
        return

    try:
        n = gravar(escolhido, valores)
    except Exception as e:
        alvo.error("Falha ao gravar: %s" % e)
        return

    alvo.success("%d registro(s) atualizado(s): %s" % (n, escolhido))
    st.rerun()
'''


def gerar(regra, origem):
    def d(v):
        return json.dumps(v, ensure_ascii=False, indent=4)

    trocas = {
        "@@@TITULO@@@": regra["titulo"],
        "@@@ORIGEM@@@": origem,
        "@@@META@@@": d({
            "id": regra["id"],
            "titulo": regra["titulo"],
            "icone": regra.get("icone", "📄"),
            "ordem": regra.get("ordem", 50),
            "descricao": regra.get("descricao", ""),
        }),
        "@@@SQL@@@": regra["fonte"]["sql"].strip(),
        "@@@LIMITE@@@": int(regra["fonte"].get("limite") or 0),
        "@@@CHAVE@@@": regra.get("chave", ""),
        "@@@TABELA@@@": (regra.get("formulario") or {}).get("tabela", ""),
        "@@@CAMPOS@@@": d((regra.get("formulario") or {}).get("campos") or []),
        "@@@FILTROS@@@": d(regra.get("filtros") or []),
        "@@@COLUNAS@@@": d(regra.get("colunas") or []),
    }
    saida = TEMPLATE
    for marca, valor in trocas.items():
        saida = saida.replace(marca, str(valor))
    if "@@@" in saida:
        raise ValueError("marcador nao substituido no template")
    return saida


INIT = '''"""Telas geradas a partir dos JSON desta pasta."""
import importlib
import json
from pathlib import Path

PASTA = Path(__file__).parent
CACHE = {}


def registradas(forcar=False):
    """[(ordem, id, titulo, icone, render)] lido dos JSON da pasta."""
    if CACHE and not forcar:
        return CACHE["telas"]
    itens = []
    for arq in sorted(PASTA.glob("*.json")):
        try:
            regra = json.loads(arq.read_text(encoding="utf-8"))
        except Exception as e:
            print("aviso: %s invalido (%s)" % (arq.name, e))
            continue
        ident = regra.get("id") or arq.stem
        try:
            modulo = importlib.import_module("telas.%s" % ident)
        except Exception as e:
            print("aviso: telas/%s.py nao importou (%s)" % (ident, e))
            continue
        itens.append((int(regra.get("ordem") or 50), ident,
                      regra.get("titulo", ident),
                      regra.get("icone", "📄"), modulo.render))
    itens.sort(key=lambda t: (t[0], t[1]))
    CACHE["telas"] = itens
    return itens


def renderizar(ident, container=None):
    for _, atual, _, _, render in registradas():
        if atual == ident:
            return render(container)
    raise KeyError("tela nao encontrada: %s" % ident)
'''

BLOCO_LIGACAO = [
    "",
    "# >>> telas geradas por criar_tela.py",
    "try:",
    "    from telas import registradas, renderizar as render_tela",
    "except Exception:",
    "    registradas = None",
    "    render_tela = None",
    "# <<< telas geradas",
]


def ligar_main(mostrar=True):
    if not MAIN.is_file():
        return "main.py nao encontrado; pulei a ligacao"
    texto = MAIN.read_text(encoding="utf-8-sig")
    if "# >>> telas geradas" in texto:
        return "ponto de extensao ja existe no main.py"
    novo = texto.rstrip("\n") + "\n" + "\n".join(BLOCO_LIGACAO) + "\n"
    try:
        compile(novo, "main.py", "exec")
    except SyntaxError as e:
        return "NAO ligado: o resultado nao compila (%s)" % e.msg
    if mostrar:
        return novo[novo.index("# >>> telas geradas") - 80:][:600]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(MAIN, MAIN.with_suffix(".py.bak_telas_%s" % stamp))
    MAIN.write_text(novo, encoding="utf-8")
    return "ligado no main.py (backup .bak_telas_%s)" % stamp


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}

    if "--esquema" in flags:
        PASTA.mkdir(exist_ok=True)
        destino = PASTA / "exemplo.json"
        destino.write_text(json.dumps(MODELO, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
        print("modelo gravado em %s" % destino)
        print()
        print(destino.read_text(encoding="utf-8"))
        return

    if "--listar" in flags:
        if not PASTA.is_dir():
            print("pasta telas/ ainda nao existe")
            return
        for arq in sorted(PASTA.glob("*.py")):
            if arq.name != "__init__.py":
                print("  %-24s %6d bytes" % (arq.name, arq.stat().st_size))
        return

    if not args:
        print(__doc__)
        return

    origem = Path(args[0])
    if not origem.is_file():
        sys.exit("JSON nao encontrado: %s" % origem)
    try:
        regra = json.loads(origem.read_text(encoding="utf-8"))
    except Exception as e:
        sys.exit("JSON invalido: %s" % e)

    erros = validar(regra)
    if erros:
        print("REGRA INVALIDA:")
        for e in erros:
            print("  - %s" % e)
        sys.exit(1)

    try:
        codigo = gerar(regra, origem.name)
    except Exception as e:
        sys.exit("falha ao gerar: %s" % e)

    try:
        compile(codigo, "gerado", "exec")
    except SyntaxError as e:
        sys.exit("codigo gerado nao compila (linha %s): %s" % (e.lineno, e.msg))

    destino = PASTA / ("%s.py" % regra["id"])

    print("=" * 70)
    print("REGRA: %s" % origem)
    print("=" * 70)
    print("  id        : %s" % regra["id"])
    print("  titulo    : %s" % regra["titulo"])
    print("  sql       : %s" % regra["fonte"]["sql"].strip()[:56])
    print("  chave     : %s" % (regra.get("chave") or "(sem edicao)"))
    print("  filtros   : %d" % len(regra.get("filtros") or []))
    print("  colunas   : %s" % ", ".join(regra.get("colunas") or [])[:56])
    campos = (regra.get("formulario") or {}).get("campos") or []
    print("  formulario: %s" % (
        ", ".join("%s:%s" % (c["campo"], c.get("tipo", "texto")) for c in campos)
        or "(somente leitura)"))
    print()
    print("  destino   : %s" % destino)
    print("  codigo    : %d linhas, %d bytes" % (codigo.count("\n") + 1, len(codigo)))

    if "--dry-run" in flags:
        print()
        print("dry-run: nada gravado. Primeiras linhas:")
        for linha in codigo.splitlines()[:18]:
            print("  | %s" % linha)
        return

    PASTA.mkdir(exist_ok=True)
    init = PASTA / "__init__.py"
    if not init.is_file():
        init.write_text(INIT, encoding="utf-8")
        print("  criado    : %s" % init)

    if destino.is_file():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        bak = destino.with_suffix(".py.bak_%s" % stamp)
        shutil.copy2(destino, bak)
        print("  backup    : %s" % bak.name)

    destino.write_text(codigo, encoding="utf-8")
    print("  gravado   : %s" % destino)

    if "--ligar" in flags:
        print()
        print(ligar_main(mostrar=False))
    elif MAIN.is_file() and "# >>> telas geradas" not in MAIN.read_text(encoding="utf-8-sig"):
        print()
        print("Para o main.py enxergar as telas, rode uma vez:")
        print("  python criar_tela.py %s --ligar" % origem)

    print()
    print("Use no main.py:  render_tela(\"%s\")" % regra["id"])


if __name__ == "__main__":
    main()
