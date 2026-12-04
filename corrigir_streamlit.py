from pathlib import Path
import ast, re

ALVO = Path("main.py") if Path("main.py").exists() else Path("main_streamlit.py")
raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

print("arquivo:", ALVO.name, "| linhas:", src.count("\n") + 1)
print()

print("--- linhas com 'key' e 'campo_' ---")
achou_key = False
for i, l in enumerate(src.split("\n"), 1):
    if "key" in l and "campo_" in l:
        achou_key = True
        print(f"{i:>5}| {l!r}")
if not achou_key:
    print("  (nenhuma)")
    for i, l in enumerate(src.split("\n"), 1):
        if "text_input" in l:
            print(f"{i:>5}| {l!r}")
print()

aplicados, avisos = [], []


def trocar_funcao(texto, nome, novo):
    arvore = ast.parse(texto)
    no = next((n for n in arvore.body
               if isinstance(n, ast.FunctionDef) and n.name == nome), None)
    if no is None:
        return None
    ini = min([no.lineno] + [d.lineno for d in no.decorator_list]) - 1
    linhas = texto.split("\n")
    linhas[ini:no.end_lineno] = novo.split("\n")
    return "\n".join(linhas)


# 1 ------------------------------------------------------------- _converter
CONVERTER = '''def _converter(campo: str, texto: str):
    """Converte o texto digitado para o tipo certo do campo.

    Antes o ponto era removido sempre: "28.47" virava 2847.00.
    """
    t = (texto or "").strip().replace("R$", "").replace(" ", "")
    if not t:
        return ""
    if campo.startswith("valor"):
        if "," in t and "." in t:
            # Com os dois separadores, o ultimo manda: 1.234,56 e 1234.56.
            if t.rfind(",") > t.rfind("."):
                t = t.replace(".", "").replace(",", ".")
            else:
                t = t.replace(",", "")
        elif "," in t:
            t = t.replace(",", ".")
        try:
            return round(float(t), 2)
        except ValueError:
            return texto.strip()
    if campo == "cnpj":
        return "".join(c for c in t if c.isdigit())
    return t'''

if "o ultimo separador manda" in src:
    avisos.append("1. _converter ja estava corrigido")
else:
    trocado = trocar_funcao(src, "_converter", CONVERTER)
    if trocado is None:
        avisos.append("1. _converter NAO encontrado no arquivo")
    else:
        src = trocado
        aplicados.append("1. _converter aceita 28.47 e 28,47")

# 2 ------------------------------------------------------- chave por remessa
padrao = re.compile(r'(?m)^(?P<ind>[ \t]*)key\s*=\s*f?["\']campo_\{campo\}["\'],?[ \t]*$')
m = padrao.search(src)
if not m:
    avisos.append("2. chave do campo NAO encontrada — veja o diagnostico acima")
else:
    ind = m.group("ind")
    nova = (
        ind + "# A chave inclui a remessa. Sem isso, o texto digitado\n"
        + ind + "# na remessa A aparecia ao abrir a B.\n"
        + ind + "key=f\"campo_{st.session_state.get('remessa_aberta')}_{campo}\","
    )
    src = src[:m.start()] + nova + src[m.end():]
    aplicados.append("2. chave do campo inclui a remessa")

# 3 --------------------------------------------------------------- dashboard
DASHBOARD = '''def _pagina_dashboard():
    """Dashboard de acompanhamento.

    Antes chamava dashboard.mostrar_dashboard(), que desenha com print().
    No Streamlit a tela ficava em branco: print nao vai para a interface.
    """
    st.title("3. Dashboard de acompanhamento")

    try:
        registros = db.listar()
    except Exception as e:
        _erro_amigavel(e)
        return

    if not registros:
        st.info("Nenhum reembolso no banco ainda.")
        return

    total = len(registros)
    por_status = {}
    for r in registros:
        chave = r.get("status") or "—"
        por_status[chave] = por_status.get(chave, 0) + 1

    conferidos = por_status.get(Status.CONFERIDO, 0)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", total)
    c2.metric("Conferidos", f"{conferidos} ({conferidos / total * 100:.0f}%)")
    c3.metric("Pendentes", total - conferidos)
    c4.metric(
        "Valor reembolsado",
        _formatar_reais(sum(r.get("valor_reembolso_cliente") or 0 for r in registros)),
    )

    dias = [r["dias_reembolso"] for r in registros
            if r.get("dias_reembolso") is not None]
    if dias:
        st.caption(
            f"Tempo medio entre pagamento e reembolso: "
            f"{sum(dias) / len(dias):.1f} dias ({len(dias)} remessa(s) com data)."
        )

    st.subheader("Por status")
    st.dataframe(
        sorted(
            ({"Status": s, "Quantidade": q, "%": f"{q / total * 100:.0f}%"}
             for s, q in por_status.items()),
            key=lambda x: -x["Quantidade"],
        ),
        use_container_width=True,
        hide_index=True,
    )

    try:
        historico = ps.historico_recente(10)
    except Exception:
        historico = []
    if historico:
        st.subheader("Ultimas movimentacoes")
        st.dataframe(
            [
                {
                    "Quando": (h.get("criado_em") or "")[:19],
                    "Remessa": h.get("numero_remessa"),
                    "De": h.get("status_anterior"),
                    "Para": h.get("status_novo"),
                }
                for h in historico
            ],
            use_container_width=True,
            hide_index=True,
        )'''

if "print nao vai para a interface" in src:
    avisos.append("3. dashboard ja estava corrigido")
else:
    novo = trocar_funcao(src, "_pagina_dashboard", DASHBOARD)
    if novo is None:
        avisos.append("3. _pagina_dashboard NAO encontrado no arquivo")
    else:
        src = novo
        aplicados.append("3. dashboard desenha com st.metric")

# ------------------------------------------------------------------ gravar
ast.parse(src)

if not aplicados:
    print("nada aplicado — arquivo NAO foi alterado.")
else:
    bak = Path(ALVO.stem + "_antes_correcoes.py.bak")
    bak.write_bytes(raw)
    ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("sintaxe OK | gravado em", ALVO.name, "| backup:", bak.name)
    for a in aplicados:
        print("  +", a)

for a in avisos:
    print("  !", a)
