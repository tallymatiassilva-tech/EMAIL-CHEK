"""Impede que fatura da Jadlog seja classificada como comprovante do cliente.

DRY-RUN POR PADRAO. Nao altera nada sem --aplicar.

O PROBLEMA
    document_classifier.classificar() devolve COMPROVANTE do cliente para
    os PDFs de invoice da Jadlog. O pipeline entao grava a fatura em
    caminho_comp_cliente, a conciliacao tenta casar fatura com reembolso
    e a estatistica conta FATURA DA JADLOG como banco pagador.

    Desvincular no banco resolve hoje. Sem esta regra, qualquer
    reprocessamento total vincula as tres faturas de novo.

COMO O PATCH FUNCIONA
    Nao substitui trecho dentro da funcao. Anexa um wrapper no FIM do
    modulo:

        _classificar_original = classificar
        def classificar(caminho, texto=None):
            ... se o texto for de fatura, devolve tipo desconhecido ...
            ... senao delega para o original ...

    Vantagem: um unico ponto de insercao, sem depender de ancora interna.
    `from document_classifier import classificar` passa a receber o
    wrapper, porque o binding acontece depois do modulo executar.

COMO RECONHECE FATURA
    Forte (basta um): 'invoice jadlog', 'n da fatura', 'fatura interna',
                      'prestacao de servicos de transp'
    Fraco (precisa 2): 'data venc.', 'imposto sobre venda', 'subtotal',
                       'as contas atrasadas'
    Fraca so vale se o texto citar 'jadlog'. Comprovante de transferencia
    nao tem nenhum desses sinais, entao nao e afetado.

TIPO DEVOLVIDO
    O mesmo que o pipeline usa para documento nao reconhecido
    (TipoDoc.DESCONHECIDO lido do config). Consequencia esperada: as
    faturas passam a aparecer como "nao identificadas", nao como
    comprovante. Isso e o comportamento correto.

TESTES QUE RODAM NO --aplicar
    1. as faturas conhecidas precisam sair como desconhecido
    2. comprovantes do cliente ja vinculados precisam CONTINUAR sendo
       comprovante (regressao)
    Se algum teste falhar, o patch e revertido automaticamente.

USO
    python patch_fatura_classifier.py                 # dry-run
    python patch_fatura_classifier.py --aplicar
    python patch_fatura_classifier.py --aplicar --forcar
"""
import importlib
import re
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

ALVO = Path("document_classifier.py")
MARCA = "# === PATCH FATURA (adapta) ==="
APLICAR = "--aplicar" in sys.argv
FORCAR = "--forcar" in sys.argv


def ler_modulo():
    raw = ALVO.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw.decode("utf-8-sig"), bom


# ----------------------------------------------------------------- fonte
if not ALVO.is_file():
    raise SystemExit("nao encontrei %s nesta pasta" % ALVO)

fonte, tinha_bom = ler_modulo()

if MARCA in fonte:
    print("  patch ja aplicado em %s. nada a fazer." % ALVO)
    raise SystemExit(0)

if "def classificar(" not in fonte:
    raise SystemExit(
        "nao achei 'def classificar(' em %s. Nada foi alterado." % ALVO
    )

# ------------------------------------------------------------- tipo alvo
try:
    from config import TipoDoc
    TIPO_ALVO = str(TipoDoc.DESCONHECIDO)
except Exception:
    TIPO_ALVO = "DOCUMENTO_DESCONHECIDO"

candidatos = sorted(set(re.findall(r"[\"']([A-Z_]*DESCONHECID[OA-Z_]*)[\"']", fonte)))
print("=" * 78)
print("PATCH: fatura nao pode ser comprovante do cliente")
print("=" * 78)
print("  arquivo           : %s (%.1f KB)" % (ALVO, ALVO.stat().st_size / 1024))
print("  tipo de documento : %s" % TIPO_ALVO)
print("  rotulos de desconhecido citados no modulo: %s"
      % (", ".join(candidatos) or "(nenhum literal)"))
if candidatos and TIPO_ALVO not in candidatos:
    print()
    print("  ATENCAO: o config usa '%s' e o modulo cita %s."
          % (TIPO_ALVO, candidatos))
    print("  Vou devolver o valor do config, que e o que o pipeline usa")
    print("  para agrupar DESCONHECIDO. Confira os testes antes de aprovar.")

# ------------------------------------------------------------- o patch
BLOCO = '''

# === PATCH FATURA (adapta) =================================================
# Fatura da Jadlog nao e comprovante de pagamento. Este bloco roda antes da
# classificacao original e devolve tipo desconhecido quando o texto tem
# sinais de invoice, evitando que a fatura seja gravada como comprovante
# do cliente em caminho_comp_cliente.
import re as _re_fatura

_FATURA_FORTE = _re_fatura.compile(
    r"invoice\\s+jadlog"
    r"|n[\\u00ba\\u00b0o]?\\s*da\\s*fatura"
    r"|fatura\\s+interna"
    r"|presta[c\\u00e7][a\\u00e3]o\\s+de\\s+servi[c\\u00e7]os\\s+de\\s+transp",
    _re_fatura.I,
)
_FATURA_FRACA = _re_fatura.compile(
    r"data\\s+venc\\.?"
    r"|imposto\\s+sobre\\s+venda"
    r"|subtotal"
    r"|as\\s+contas\\s+atrasadas",
    _re_fatura.I,
)
_TIPO_FATURA = "__TIPO__"


def _parece_fatura(t):
    if not t:
        return False
    n = _re_fatura.sub(r"\\s+", " ", t).lower()
    if _FATURA_FORTE.search(n):
        return True
    if "jadlog" not in n:
        return False
    return len(set(_FATURA_FRACA.findall(n))) >= 2


def _texto_para_fatura(caminho):
    try:
        try:
            import pymupdf as _pm
        except ImportError:
            import fitz as _pm
        with _pm.open(caminho) as d:
            return "\\n".join(p.get_text() for p in d)
    except Exception:
        return ""


_classificar_sem_patch = classificar


def classificar(caminho, texto=None):
    """Wrapper: fatura nunca sai como comprovante do cliente."""
    t = texto if texto else _texto_para_fatura(caminho)
    try:
        if _parece_fatura(t):
            return (_TIPO_FATURA, 0.0)
    except Exception:
        pass
    try:
        return _classificar_sem_patch(caminho, t)
    except TypeError:
        return _classificar_sem_patch(caminho)

# === fim do patch ==========================================================
'''.replace("__TIPO__", TIPO_ALVO)

proposto = fonte.rstrip("\n") + "\n" + BLOCO + "\n"

try:
    compile(proposto, str(ALVO), "exec")
except SyntaxError as e:
    raise SystemExit(
        "proposta invalida, nada gravado: linha %s: %s" % (e.lineno, e.msg)
    )

print()
print("  sintaxe da proposta : OK")
print("  marcador            : %s" % MARCA)

# ------------------------------------------------------------- testes secos
print()
print("=" * 78)
print("TESTES COM O CODIGO PROPOSTO (sem gravar)")
print("=" * 78)

namespace = {"__name__": "document_classifier_patch_teste", "__file__": str(ALVO)}
try:
    exec(compile(proposto, str(ALVO), "exec"), namespace)
except Exception:
    traceback.print_exc()
    raise SystemExit("a proposta nao executou. nada foi gravado.")

testar_fn = namespace["classificar"]


def rotulo(res):
    return str(res[0] if isinstance(res, tuple) else res)


# faturas conhecidas
with db.cursor() as c:
    c.execute("PRAGMA table_info(reembolsos)")
    cols = {dict(r)["name"] for r in c.fetchall()}
    campos = ["numero_remessa", "caminho_comp_cliente"]
    for op in ("instituicao_comprovante", "layout_comprovante"):
        if op in cols:
            campos.append(op)
    c.execute(
        "SELECT %s FROM reembolsos WHERE caminho_comp_cliente IS NOT NULL "
        "AND caminho_comp_cliente <> ''" % ", ".join(campos)
    )
    regs = [dict(r) for r in c.fetchall()]

faturas = []
for r in regs:
    nome = Path(r["caminho_comp_cliente"]).name
    if (r.get("instituicao_comprovante") == "FATURA DA JADLOG"
            or (r.get("layout_comprovante") or "").lower() == "fatura"
            or re.search(r"invoice|fatura", nome, re.I)):
        faturas.append(Path(r["caminho_comp_cliente"]))

if not faturas:
    for p in Path(".").rglob("*.pdf"):
        if re.search(r"invoice|fatura", p.name, re.I):
            faturas.append(p)

comprovantes = []
for r in regs:
    p = Path(r["caminho_comp_cliente"])
    if p in faturas or not p.is_file():
        continue
    if (r.get("layout_comprovante") or "").lower() == "fatura":
        continue
    comprovantes.append(p)
    if len(comprovantes) >= 6:
        break

ok = 0
total = 0
for p in faturas[:6]:
    if not p.is_file():
        continue
    total += 1
    r = rotulo(testar_fn(p))
    aceito = r == TIPO_ALVO
    ok += 1 if aceito else 0
    print("  FATURA      %-44s -> %-22s %s"
          % (p.name[:44], r[:22], "OK" if aceito else "FALHOU"))

for p in comprovantes:
    total += 1
    r = rotulo(testar_fn(p))
    aceito = r != TIPO_ALVO
    ok += 1 if aceito else 0
    print("  COMPROVANTE %-44s -> %-22s %s"
          % (p.name[:44], r[:22], "OK" if aceito else "FALHOU"))

print()
print("  %d de %d teste(s) passaram" % (ok, total))
if total == 0:
    print("  nenhum PDF localizado para testar; prossiga com cautela.")

aprovado = total > 0 and ok == total
if not aprovado and not FORCAR:
    print()
    print("  PARADO: os testes nao passaram. Nada foi gravado.")
    print("  Se entender o resultado, rode com --forcar.")
    raise SystemExit(1)

# ------------------------------------------------------------- aplicar
if not APLICAR:
    print()
    print("=" * 78)
    print("DRY-RUN. Nada foi gravado.")
    print("=" * 78)
    print("  aplicar: python patch_fatura_classifier.py --aplicar")
    raise SystemExit(0)

pasta = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
pasta.mkdir(parents=True, exist_ok=True)
backup = pasta / ALVO.name
shutil.copy2(ALVO, backup)
if not backup.is_file() or backup.stat().st_size != ALVO.stat().st_size:
    raise SystemExit("backup nao conferiu. nada foi alterado.")

ALVO.write_bytes(((b"\xef\xbb\xbf" if tinha_bom else b"")
                  + proposto.encode("utf-8")))

print()
print("=" * 78)
print("APLICADO")
print("=" * 78)
print("  backup : %s" % backup.resolve())

# recarrega de verdade e repete os testes no modulo importado
for m in [k for k in list(sys.modules) if k == "document_classifier"]:
    del sys.modules[m]
try:
    real = importlib.import_module("document_classifier")
    fn = real.classificar
except Exception:
    traceback.print_exc()
    shutil.copy2(backup, ALVO)
    raise SystemExit("import falhou apos o patch; arquivo revertido.")

print()
print("  reconferencia no modulo ja gravado:")
falhas = 0
for p in faturas[:6]:
    if not p.is_file():
        continue
    r = str(fn(p)[0] if isinstance(fn(p), tuple) else fn(p))
    okk = r == TIPO_ALVO
    falhas += 0 if okk else 1
    print("    %-42s -> %-20s %s" % (p.name[:42], r[:20], "OK" if okk else "FALHOU"))
for p in comprovantes:
    r = str(fn(p)[0] if isinstance(fn(p), tuple) else fn(p))
    okk = r != TIPO_ALVO
    falhas += 0 if okk else 1
    print("    %-42s -> %-20s %s" % (p.name[:42], r[:20], "OK" if okk else "FALHOU"))

if falhas:
    shutil.copy2(backup, ALVO)
    print()
    print("  %d falha(s) apos a gravacao. Arquivo revertido do backup." % falhas)
    raise SystemExit(1)

print()
print("  OK. A fatura deixa de ser comprovante do cliente.")
print()
print("  rollback, se precisar:")
print('    copy "%s" "%s"' % (backup.resolve(), ALVO.resolve()))
print()
print("fim.")
