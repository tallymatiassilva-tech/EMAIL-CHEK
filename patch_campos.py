"""Melhora o layout de _form_campos no main.py.

MUDA APENAS O DESENHO DO FORMULARIO
  - Campos agrupados por documento: Guia / Comprovante Jadlog /
    Comprovante do cliente.
  - Marca "corrigido a mao" passa para o proprio rotulo, em vez de
    st.caption embaixo do input. Era isso que desalinhava a grade.
  - help com o nome da coluna no banco.

NAO MUDA
  st.form, o submit, _converter, _normalizar, aplicar_correcoes,
  o loop de gravacao. Tudo a partir de "if not enviar:" fica igual.

MOSTRA TAMBEM
  O conteudo real de CAMPOS_PAINEL (lido por ast, sem importar o
  main.py) e a que grupo cada campo foi atribuido.

USO
  python patch_campos.py            # so mostra
  python patch_campos.py --aplicar  # grava, com backup
"""
import ast
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv
ALVO = Path("main.py")
if not ALVO.is_file():
    sys.exit("main.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()

print("=" * 74)
print("1. CAMPOS_PAINEL (lido por ast, sem importar o main.py)")
print("=" * 74)
paineis = None
try:
    for no in ast.parse(orig).body:
        if isinstance(no, ast.Assign):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name) and alvo.id == "CAMPOS_PAINEL":
                    paineis = ast.literal_eval(no.value)
except Exception as e:
    print("  nao consegui ler: %s" % e)

def grupo(coluna):
    c = (coluna or "").lower()
    if c.endswith("_jadlog"):
        return "Comprovante Jadlog"
    if c.endswith("_cliente"):
        return "Comprovante do cliente"
    return "Guia"

if paineis:
    print("  %d campos" % len(paineis))
    print()
    for campo, rotulo, coluna in paineis:
        print("  %-26s %-30s %-24s -> %s" % (
            campo, str(rotulo)[:28], str(coluna)[:22], grupo(coluna)))
else:
    print("  CAMPOS_PAINEL nao localizado - veja a saida acima")

print()
print("=" * 74)
print("2. BLOCO ATUAL DE _form_campos")
print("=" * 74)
ini = next((k for k, l in enumerate(linhas) if l.startswith("def _form_campos(")), None)
if ini is None:
    sys.exit("def _form_campos nao encontrado")
fim = len(linhas)
for k in range(ini + 1, len(linhas)):
    if linhas[k].startswith("def ") or linhas[k].startswith("CAMPOS_"):
        fim = k
        break

a = next((k for k in range(ini, fim) if 'st.subheader("Campos")' in linhas[k]), None)
b = next((k for k in range(ini, fim) if "st.form_submit_button(" in linhas[k]), None)
if a is None or b is None or b < a:
    sys.exit("nao localizei o inicio/fim do bloco do formulario")

for k in range(a, b + 1):
    print("  %4d | %s" % (k + 1, linhas[k][:88]))

NOVO = '''    st.subheader("Campos")
    st.caption(
        "Deixe em branco para não alterar. Valores aceitam 28,47 e 28.47. "
        "Campos com ✎ foram corrigidos à mão e prevalecem sobre o PDF."
    )

    def _grupo(coluna: str) -> str:
        """Só para o layout: agrupa o campo pelo documento de origem."""
        c = (coluna or "").lower()
        if c.endswith("_jadlog"):
            return "Comprovante Jadlog"
        if c.endswith("_cliente"):
            return "Comprovante do cliente"
        return "Guia"

    with st.form(f"form_{remessa}"):
        entradas = {}
        for grupo in ("Guia", "Comprovante Jadlog", "Comprovante do cliente"):
            itens = [t for t in CAMPOS_PAINEL if _grupo(t[2]) == grupo]
            if not itens:
                continue
            st.markdown("**%s**" % grupo)
            cols = st.columns(min(len(itens), 3))
            for i, (campo, rotulo, coluna) in enumerate(itens):
                with cols[i % len(cols)]:
                    valor = row.get(coluna)
                    marca = " ✎" if coluna in manuais else ""
                    entradas[campo] = st.text_input(
                        rotulo + marca,
                        value="" if valor in (None, "") else str(valor),
                        key=f"f_{remessa}_{campo}",
                        help="Coluna no banco: %s" % coluna,
                    )
        enviar = st.form_submit_button("Salvar correções", type="primary")
'''.splitlines()

novas = linhas[:a] + NOVO + linhas[b + 1:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
print("=" * 74)
print("3. DEPOIS")
print("=" * 74)
for k in range(a, min(len(novas), a + len(NOVO) + 6)):
    print("  %4d | %s" % (k + 1, novas[k][:88]))

print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

print()
print("=" * 74)
print("4. visualizador.py")
print("=" * 74)
v = Path("visualizador.py")
if not v.is_file():
    print("  AUSENTE")
else:
    t = v.read_text(encoding="utf-8-sig")
    print("  abas de texto (v8): %s" % (
        "SIM" if "Texto do arquivo" in t else "NAO - aplique o v8 e reinicie"))

if not APLICAR:
    print()
    print("Nada gravado. Para aplicar:")
    print("  python patch_campos.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_campos_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
print("Reinicie:  Ctrl+C  e  streamlit run main.py")
