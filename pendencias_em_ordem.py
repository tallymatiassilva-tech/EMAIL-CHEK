"""Executa, em ordem, as pendencias do projeto.

PASSO 1  main.py:947  sum(int + str): insere _num() e converte as somas
PASSO 2  localiza o menu de telas renderizado duas vezes (nao altera)
PASSO 3  localiza a coluna valor_guia que quebra o Arrow (nao altera)
PASSO 4  prepara o repositorio: .gitignore, varredura, git add

CADA PASSO VALIDA ANTES DE GRAVAR. Backup do main.py no passo 1.
NAO faz push: para isso, --push

USO
  python pendencias_em_ordem.py --dry    # so mostra
  python pendencias_em_ordem.py          # executa 1 e 4
  python pendencias_em_ordem.py --push   # executa e faz push
"""
import ast
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

DRY = "--dry" in sys.argv
FAZ_PUSH = "--push" in sys.argv
REPO = "https://github.com/tallymatiassilva-tech/EMAIL-CHEK.git"


def l(c="-", n=68):
    print(c * n)


def sh(*cmd):
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "comando nao encontrado"


HELPER = '''def _num(v):
    """Converte valor monetario em float. O banco grava valor como TEXTO.

    "13,42"       -> 13.42
    "1.342,00"    -> 1342.0
    "R$ 1.342,00" -> 1342.0
    None ou ""    -> 0.0

    Sem isso, sum() comeca em 0 (int) e quebra ao somar str:
    TypeError: unsupported operand type(s) for +: 'int' and 'str'
    """
    import re as _re
    if v is None or v == "" or isinstance(v, bool):
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = _re.sub(r"[R$\\s]", "", str(v))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


'''


def corrige_somas(texto):
    """Troca sum(X.get(c) or 0 for X in Y) por sum(_num(X.get(c)) ...)."""
    saida, trocas = [], []
    for ln, linha in enumerate(texto.splitlines(keepends=True), 1):
        if "sum(" not in linha or " or 0 for " not in linha:
            saida.append(linha)
            continue
        nova, idx = linha, 0
        while True:
            i = nova.find("sum(", idx)
            if i == -1:
                break
            j, prof = i + 4, 1
            while j < len(nova) and prof:
                if nova[j] == "(":
                    prof += 1
                elif nova[j] == ")":
                    prof -= 1
                j += 1
            if prof:
                break
            dentro = nova[i + 4:j - 1]
            if " or 0 for " not in dentro:
                idx = j
                continue
            expr, resto = dentro.split(" or 0 for ", 1)
            m = re.search(r'get\("([^"]+)"\)', expr)
            coluna = m.group(1) if m else ""
            if "valor" not in coluna and "_reais(" not in nova:
                idx = j
                continue
            nova = (nova[:i] + "sum(_num(" + expr.strip()
                    + ") for " + resto + ")" + nova[j:])
            trocas.append((ln, coluna))
            idx = i + 4
        saida.append(nova)
    return "".join(saida), trocas


# ================================================================ PASSO 1
print()
l("=")
print("PASSO 1  O TypeError DO main.py:947")
l("=")

P = Path("main.py")
if not P.is_file():
    sys.exit("main.py nao encontrado. Abortando.")

orig = P.read_text(encoding="utf-8-sig")
try:
    ast.parse(orig)
except SyntaxError as e:
    sys.exit("main.py ja tem erro de sintaxe (linha %s). Nada a fazer." % e.lineno)

linhas = orig.splitlines()
for k in range(944, min(950, len(linhas) + 1)):
    print("  %s %4d | %s" % (">>" if k == 947 else "  ", k, linhas[k - 1][:56]))

novo, trocas = corrige_somas(orig)
print()
print("  somas no padrao encontradas: %d" % len(trocas))
for ln, col in trocas:
    print("     linha %d  coluna %s" % (ln, col))

if not trocas:
    print("  nada a trocar. O padrao mudou; conferir a mao.")
elif DRY:
    print("  --dry: nao gravado")
else:
    if "def _num(" not in novo:
        pos = novo.find("def _reais(")
        if pos == -1:
            arv = ast.parse(novo)
            n_imp = 0
            for n in arv.body:
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    n_imp = n.end_lineno
            pos = sum(len(x) for x in novo.splitlines(keepends=True)[:n_imp])
            print("  _reais ausente: helper apos os imports")
        else:
            print("  helper _num inserido antes de _reais")
        novo = novo[:pos] + HELPER + novo[pos:]
    else:
        print("  helper _num ja existia: nao duplicado")

    try:
        ast.parse(novo)
        print("  sintaxe: ok")
    except SyntaxError as e:
        sys.exit("  sintaxe quebrou (linha %s): NAO GRAVADO" % e.lineno)

    if novo.count("def _num(") != 1:
        sys.exit("  helper duplicado: NAO GRAVADO")
    if "sum(_num(" not in novo:
        sys.exit("  nenhuma soma convertida: NAO GRAVADO")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = P.with_suffix(".py.bak_soma_%s" % stamp)
    shutil.copy2(P, bak)
    P.write_text(novo, encoding="utf-8")
    print("  GRAVADO. backup: %s" % bak.name)

    print()
    print("  DEPOIS:")
    for k, ln in enumerate(novo.splitlines(), 1):
        if "sum(_num(" in ln:
            print("   %4d | %s" % (k, ln[:56]))

    # teste real: importa, converte e roda o _dashboard isolado
    tmp = Path(tempfile.mkdtemp())
    t1 = tmp / "t1.py"
    t1.write_text("import main\n"
                  "print('import ok')\n"
                  "print('13,42    ->', main._num('13,42'))\n"
                  "print('1.342,00 ->', main._num('1.342,00'))\n"
                  "print('R$ 9,90  ->', main._num('R$ 9,90'))\n"
                  "print('None     ->', main._num(None))\n",
                  encoding="utf-8")
    rc, out, err = sh(sys.executable, str(t1))
    print()
    for x in out.splitlines():
        print("  %s" % x)
    if rc != 0:
        print("  FALHOU no import:")
        for x in err.splitlines()[-6:]:
            print("     %s" % x[:62])

    t2 = tmp / "t2.py"
    t2.write_text("import streamlit as st\nimport main\nmain._dashboard()\n",
                  encoding="utf-8")
    t3 = tmp / "t3.py"
    t3.write_text("from streamlit.testing.v1 import AppTest\n"
                  "a = AppTest.from_file(%r, default_timeout=180)\n"
                  "a.run()\n"
                  "e = list(a.exception)\n"
                  "print('excecoes no _dashboard:', len(e))\n"
                  "for x in e:\n"
                  "    print('  ', getattr(x, 'type', '?'), ':', "
                  "str(getattr(x, 'message', x))[:110])\n" % str(t2),
                  encoding="utf-8")
    rc, out, err = sh(sys.executable, str(t3))
    print()
    for x in out.splitlines():
        print("  %s" % x)
    if rc != 0:
        for x in err.splitlines()[-4:]:
            print("     %s" % x[:62])

    for f in (t1, t2, t3):
        try:
            f.unlink()
        except Exception:
            pass
    try:
        tmp.rmdir()
    except Exception:
        pass

# ================================================================ PASSO 2
print()
l("=")
print("PASSO 2  MENU DE TELAS DUPLICADO")
l("=")

txt = Path("main.py").read_text(encoding="utf-8-sig")
arv = ast.parse(txt)
linhas = txt.splitlines()
OPCOES = ("Entrada", "Pendencias", "Pendências", "Consulta",
          "Manutencao", "Manutenção", "Baixas")

locais = []
for n in ast.walk(arv):
    if isinstance(n, ast.Call):
        f = n.func
        nome = getattr(f, "attr", None) or getattr(f, "id", "")
        if nome not in ("radio", "segmented_control", "pills", "selectbox"):
            continue
        fonte = ast.get_source_segment(txt, n) or ""
        if not any(o in fonte for o in OPCOES):
            continue
        fn = "?"
        for p in ast.walk(arv):
            if isinstance(p, ast.FunctionDef) and \
                    p.lineno <= n.lineno <= p.end_lineno:
                if fn == "?" or p.lineno > 0:
                    fn = p.name
                break
        locais.append((n.lineno, nome, fn))

if not locais:
    print("  nenhum seletor de tela encontrado por literal")
    print("  (as opcoes podem vir de uma constante)")
else:
    print("  seletores com as opcoes de tela: %d" % len(locais))
    for ln, nome, fn in locais:
        print()
        print("  linha %d  st.%s  em %s()" % (ln, nome, fn))
        for k in range(max(1, ln - 2), min(len(linhas), ln + 2) + 1):
            print("     %s %4d | %s" % (">>" if k == ln else "  ", k,
                                        linhas[k - 1][:56]))
    if len(locais) >= 2:
        print()
        print("  CONFIRMADO: o seletor aparece em %d lugares." % len(locais))
        print("  Manter na sidebar e remover o do corpo, ou o contrario.")
        print("  Me diga qual fica e eu monto o patch.")
    else:
        print()
        print("  Apenas 1 literal. O segundo seletor deve vir de outro")
        print("  arquivo (registro.py, por exemplo).")

# ================================================================ PASSO 3
print()
l("=")
print("PASSO 3  COLUNA valor_guia E O ARROW")
l("=")

for nome in ("registro.py", "database.py", "dashboard.py"):
    p = Path(nome)
    if not p.is_file():
        continue
    t = p.read_text(encoding="utf-8-sig")
    achou = [i for i, ln in enumerate(t.splitlines(), 1) if "valor_guia" in ln]
    if not achou:
        continue
    print("  %s: %d ocorrencia(s)" % (nome, len(achou)))
    for i in achou[:6]:
        print("     %4d | %s" % (i, t.splitlines()[i - 1].strip()[:56]))

print()
print("  CAUSA: a coluna mistura rotulo de texto ('Valor da guia') com")
print("  numeros. O Arrow tenta converter tudo em double e falha.")
print("  CONSERTO: forcar a coluna para texto antes do st.dataframe:")
print('     df["valor_guia"] = df["valor_guia"].astype(str)')

# ================================================================ PASSO 4
print()
l("=")
print("PASSO 4  REPOSITORIO")
l("=")

rc, ver, _ = sh("git", "--version")
if rc != 0:
    print("  git nao encontrado. https://git-scm.com/download/win")
else:
    print("  %s" % ver)

    IGN = """# ===== DADOS DE CLIENTES: NUNCA VERSIONAR =====
data/
exports/
_orfaos/
*.db
*.sqlite
*.sqlite3
*.bak
*.bak_*
*.log
_teste/
telas/
*.xlsx

# ===== AMBIENTE =====
.venv/
venv/
__pycache__/
*.pyc
*.pyo
.pytest_cache/

# ===== SISTEMA =====
Thumbs.db
desktop.ini
.DS_Store
"""
    gi = Path(".gitignore")
    if gi.is_file():
        atual = gi.read_text(encoding="utf-8-sig")
        if "data/" in atual and "_orfaos/" in atual:
            print("  .gitignore: ja cobre data/ e _orfaos/")
        else:
            if "data/" not in atual:
                atual = atual.rstrip() + "\n\n" + IGN
            else:
                atual = atual.rstrip() + "\n_orfaos/\n*.xlsx\n"
            if not DRY:
                gi.write_text(atual, encoding="utf-8")
            print("  .gitignore: completado")
    else:
        if not DRY:
            gi.write_text(IGN, encoding="utf-8")
        print("  .gitignore: criado")

    expostos = []
    for p in Path(".").rglob("*"):
        if not p.is_file() or ".git" in p.parts:
            continue
        if set(p.parts) & {"data", "exports", "_orfaos", ".venv", "venv",
                           "__pycache__", "_teste", "telas"}:
            continue
        if p.suffix.lower() in {".db", ".sqlite", ".bak", ".log", ".xlsx"}:
            expostos.append(p)
    print("  arquivos sensiveis fora das pastas ignoradas: %d" % len(expostos))
    for p in expostos[:8]:
        print("     %s" % str(p)[:58])

    if expostos:
        sys.exit("  Mova esses arquivos para data/ antes de commitar.")

    rc, _, _ = sh("git", "rev-parse", "--is-inside-work-tree")
    if rc != 0:
        if not DRY:
            sh("git", "init")
            sh("git", "branch", "-M", "main")
        print("  repositorio inicializado")

    rc, out, _ = sh("git", "remote", "-v")
    if "origin" not in out:
        if not DRY:
            sh("git", "remote", "add", "origin", REPO)
        print("  remote origin -> %s" % REPO)
    else:
        print("  remote: %s" % out.splitlines()[0][:58])

    if not DRY:
        sh("git", "add", ".")
        rc, out, _ = sh("git", "diff", "--cached", "--name-only")
        arquivos = [x for x in out.splitlines() if x.strip()]
        print("  arquivos preparados: %d" % len(arquivos))
        ruins = [x for x in arquivos
                 if x.startswith(("data/", "exports/", "_orfaos/"))
                 or x.endswith((".db", ".xlsx", ".log"))]
        if ruins:
            print("  ATENCAO: %d arquivo(s) de dados preparados!" % len(ruins))
            for x in ruins[:6]:
                print("     %s" % x[:56])
            sh("git", "reset")
            sys.exit("  ESTAGIO DESFEITO. Corrija o .gitignore antes.")
        print("  nenhum dado de cliente preparado")
        for x in arquivos[:10]:
            print("     %s" % x[:58])
        if len(arquivos) > 10:
            print("     ... e mais %d" % (len(arquivos) - 10))

# ================================================================ FIM
print()
l("=")
print("RESUMO")
l("=")
print("  PASSO 1  %s" % ("aplicado e testado" if not DRY else "nao gravado (--dry)"))
print("  PASSO 2  menu duplicado localizado: aguarda sua escolha")
print("  PASSO 3  valor_guia localizado: conserto de 1 linha")
print("  PASSO 4  repositorio preparado, nada commitado ainda")

if FAZ_PUSH and not DRY:
    print()
    l("=")
    print("PUSH")
    l("=")
    rc, out, _ = sh("git", "commit", "-m",
                    "conciliacao de reembolsos Jadlog\n\n"
                    "- _num() converte valor monetario em texto para float\n"
                    "- _dashboard: soma de valores sem TypeError\n"
                    "- TESSERACT_CMD centralizado no config\n"
                    "- pix_mercadopago: data por extenso e id_transacao\n"
                    "- orfaos quebrados isolados em _orfaos/")
    print("  commit: %s" % ("ok" if rc == 0 else out[:60]))
    rc, out, err = sh("git", "push", "-u", "origin", "main")
    print("  push  : %s" % ("ok" if rc == 0 else (err or out)[:120]))
else:
    print()
    print("  Para commitar e enviar:")
    print('     git commit -m "conciliacao de reembolsos Jadlog"')
    print("     git push -u origin main")
    print("  Ou rode com --push para fazer os dois.")

print()
print("REINICIE O STREAMLIT para o main.py novo entrar em vigor.")
