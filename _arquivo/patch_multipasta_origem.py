import ast, re, shutil, sys
from pathlib import Path

ALVO = Path("main.py")
if not ALVO.is_file():
    sys.exit("ABORTADO: main.py nao esta nesta pasta.")

raw = ALVO.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8-sig").replace("\r\n", "\n")

aplicados = []

def trocar(nome, antes, depois, marca):
    global src
    if marca in src:
        print("  ja aplicado, pulando:", nome)
        return
    n = src.count(antes)
    if n != 1:
        sys.exit(
            "ABORTADO: trecho '%s' encontrado %d vez(es), esperado 1. "
            "Nada foi gravado." % (nome, n)
        )
    src = src.replace(antes, depois, 1)
    aplicados.append(nome)
    print("  aplicado:", nome)


trocar(
    "selecao multipla de pastas",
    """        escolha = st.selectbox("Pasta de leitura", options=list(opcoes.keys()), index=0)
        caminho_pasta = opcoes[escolha]
""",
    """        escolhas = st.multiselect(
            "Pastas de leitura",
            options=list(opcoes.keys()),
            default=[list(opcoes.keys())[0]],
            help="Selecione uma ou varias pastas. Os e-mails das pastas "
            "escolhidas sao lidos juntos, sem repetir.",
        )
        caminhos = [opcoes[e] for e in escolhas]
""",
    '"Pastas de leitura"',
)

trocar(
    "guarda de selecao vazia",
    """            st.error(f"Destino inválido: {e}")
            return
    # A prévia pertence a uma pasta. Trocar de pasta invalida a anterior.
    if st.session_state.pasta_previa != caminho_pasta:
        st.session_state.emails_previa = None
        st.session_state.pasta_previa = None
""",
    """            st.error(f"Destino inválido: {e}")
            return
    if not caminhos:
        st.info("Selecione ao menos uma pasta para ler.")
        return
    # A prévia pertence a um conjunto de pastas. Trocar a selecao
    # invalida a anterior.
    chave_previa = tuple(caminhos)
    if st.session_state.pasta_previa != chave_previa:
        st.session_state.emails_previa = None
        st.session_state.pasta_previa = None
""",
    "chave_previa = tuple(caminhos)",
)

trocar(
    "leitura da previa em varias pastas",
    """    if carregar:
        with st.spinner("Lendo e-mails..."):
            try:
                emails = (
                    listar_emails_recursivo(caminho_pasta)
                    if recursivo
                    else listar_emails_reembolso(caminho_pasta)
                )
            except OutlookIndisponivel as e:
                st.error(f"Outlook indisponível: {e}")
                return
            except Exception as e:
                _aviso_erro(e)
                return
        st.session_state.emails_previa = emails
        st.session_state.pasta_previa = caminho_pasta
""",
    """    if carregar:
        with st.spinner(f"Lendo e-mails de {len(caminhos)} pasta(s)..."):
            emails = []
            vistos_previa = set()
            for caminho in caminhos:
                try:
                    lote = (
                        listar_emails_recursivo(caminho)
                        if recursivo
                        else listar_emails_reembolso(caminho)
                    )
                except OutlookIndisponivel as e:
                    st.error(f"Outlook indisponível: {e}")
                    return
                except Exception as e:
                    _aviso_erro(e)
                    return
                rotulo_pasta = caminho.split("/")[-1]
                for email in lote:
                    eid = email.get("entry_id")
                    if eid and eid in vistos_previa:
                        continue
                    if eid:
                        vistos_previa.add(eid)
                    email["pasta_lida"] = rotulo_pasta
                    emails.append(email)
        st.session_state.emails_previa = emails
        st.session_state.pasta_previa = chave_previa
""",
    "vistos_previa = set()",
)

trocar(
    "aviso de previa vazia",
    '        st.warning("Nenhum e-mail de reembolso encontrado nessa pasta.")',
    '        st.warning("Nenhum e-mail de reembolso encontrado nas pastas escolhidas.")',
    "nas pastas escolhidas",
)

trocar(
    "download em varias pastas",
    """    if st.button("Confirmar download", type="primary"):
        with st.spinner("Baixando anexos... isso pode levar alguns minutos."):
            try:
                resultado = coletar_todos(caminho_pasta, destino, recursivo=recursivo)
            except Exception as e:
                _aviso_erro(e)
                return
        if not resultado.get("ok"):
            st.error(f"Erro: {resultado.get('erro')}")
            return
        remessas = resultado.get("remessas", {})
        total = sum(len(r["anexos"]) for r in remessas.values())
        pulados = sum(1 for r in remessas.values() if r.get("pulado"))
        st.session_state.emails_previa = None
        st.session_state.pasta_previa = None
        st.session_state.mensagem = (
            "success",
            f"Coleta concluída: {resultado['total_emails']} e-mail(s), "
            f"{len(remessas)} remessa(s), {total} anexo(s), {pulados} pulada(s).",
        )
        st.rerun()
""",
    """    if st.button("Confirmar download", type="primary"):
        with st.spinner(
            f"Baixando anexos de {len(caminhos)} pasta(s)... "
            "isso pode levar alguns minutos."
        ):
            remessas = {}
            total_emails = 0
            falhas = []
            try:
                for caminho in caminhos:
                    parcial = coletar_todos(
                        caminho, destino, recursivo=recursivo
                    )
                    if not parcial.get("ok"):
                        falhas.append(
                            f"{caminho}: {parcial.get('erro') or 'falhou'}"
                        )
                        continue
                    total_emails += parcial.get("total_emails", 0)
                    for remessa, dados in (parcial.get("remessas") or {}).items():
                        atual = remessas.setdefault(
                            remessa,
                            {"anexos": [], "pulado": True, "sem_anexo": False},
                        )
                        atual["anexos"].extend(dados.get("anexos") or [])
                        if dados.get("anexos"):
                            atual["pulado"] = False
                            atual["sem_anexo"] = False
                        elif dados.get("sem_anexo"):
                            atual["sem_anexo"] = True
            except Exception as e:
                _aviso_erro(e)
                return
        if falhas:
            st.warning("Falha em " + "; ".join(falhas))
        total = sum(len(r["anexos"]) for r in remessas.values())
        pulados = sum(1 for r in remessas.values() if r.get("pulado"))
        st.session_state.emails_previa = None
        st.session_state.pasta_previa = None
        st.session_state.mensagem = (
            "success",
            f"Coleta concluída: {total_emails} e-mail(s), "
            f"{len(remessas)} remessa(s), {total} anexo(s), {pulados} pulada(s).",
        )
        st.rerun()
""",
    "parcial = coletar_todos(",
)

# --- coluna Pasta na tabela da previa ---
if '"Pasta": ' in src:
    print("  ja aplicado, pulando: coluna Pasta")
else:
    padrao = re.compile(r"^    linhas = \[\n.*?\n    \]\n", re.S | re.M)
    achados = padrao.findall(src)
    if len(achados) != 1:
        sys.exit(
            "ABORTADO: bloco 'linhas = [...]' encontrado %d vez(es). "
            "Nada foi gravado." % len(achados)
        )
    NOVO = '''    linhas = []
    for r, l in list(por_remessa.items())[:15]:
        pastas = sorted({(e.get("pasta_lida") or "—") for e in l})
        linhas.append(
            {
                "Remessa": r,
                "Pasta": ", ".join(pastas) if pastas else "—",
                "E-mails": len(l),
                "Anexos": sum(max(int(e.get("anexos") or 0), 0) for e in l),
            }
        )
'''
    src = padrao.sub(NOVO, src, count=1)
    aplicados.append("coluna Pasta na previa")
    print("  aplicado: coluna Pasta na previa")

sobras = [i + 1 for i, l in enumerate(src.splitlines()) if "caminho_pasta" in l]
if sobras:
    sys.exit(
        "ABORTADO: 'caminho_pasta' ainda aparece nas linhas %s. "
        "Nada foi gravado." % sobras
    )

ast.parse(src)
shutil.copy2(ALVO, "main_antes_multipasta.bak")
ALVO.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
print()
print("PATCH APLICADO em main.py")
print("alteracoes:", ", ".join(aplicados) if aplicados else "nenhuma (ja estava)")
print("backup: main_antes_multipasta.bak")
