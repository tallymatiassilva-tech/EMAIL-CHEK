"""Patch fatura no document_classifier - v2, com teste diferencial.

DRY-RUN POR PADRAO. Nao altera nada sem --aplicar.

O QUE MUDOU DA v1
    1. BUG CORRIGIDO NO WRAPPER
       v1 fazia: t = texto or texto_do_pdf(caminho); original(caminho, t)
       Para imagem, t virava "" e o original recebia "" no lugar de None,
       o que pode desligar o fallback de OCR dele. Agora o argumento e
       repassado intacto; o texto extraido serve SO para a deteccao.

    2. TESTE DIFERENCIAL NO LUGAR DE EXPECTATIVA
       v1 exigia que todo comprovante saisse reconhecido. Errado: alguns
       comprovantes sao imagem sem OCR e o classificador legitimamente
       nao os reconhece, com ou sem patch.
       v2 compara ORIGINAL x PATCH no mesmo arquivo e cobra apenas o
       invariante: nada que nao seja fatura pode mudar de resultado.

CRITERIO DE APROVACAO
    fatura      : DEVE mudar para o tipo desconhecido
    nao fatura  : NAO PODE mudar, seja qual for o resultado atual
    Qualquer mudanca em nao fatura e regressao e bloqueia a gravacao.

USO
    python patch_fatura_classifier_v2.py
    python patch_fatura_classifier_v2.py --aplicar
    python patch_fatura_classifier_v2.py --aplicar --forcar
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


def rotulo(res):
    return str(res[0] if isinstance(res, tuple) else res)


if not ALVO.is_file():
    raise SystemExit("nao encontrei %s nesta pasta" % ALVO)

raw = ALVO.read_bytes()
tinha_bom = raw.startswith(b"\xef\xbb\xbf")
fonte = raw.decode("utf-8-sig")

if MARCA in fonte:
    print("  patch ja aplicado em %s. nada a fazer." % ALVO)
    raise SystemExit(0)

if "def classificar(" not in fonte:
    raise SystemExit("nao achei 'def classificar(' em %s. nada alterado." % ALVO)

try:
    from config import TipoDoc
    TIPO_ALVO = str(TipoDoc.DESCONHECIDO)
except Exception:
    TIPO_ALVO = "DOCUMENTO_DESCONHECIDO"

# ------------------------------------------------------------------ patch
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


def _texto_do_pdf(caminho):
    """Texto para DETECCAO. Nao e repassado ao classificador original."""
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
    """Wrapper: fatura nunca sai como comprovante do cliente.

    O argumento `texto` e repassado EXATAMENTE como recebido. Passar ""
    no lugar de None desligaria o fallback de OCR do classificador
    original e faria imagem perder a classificacao que ja funcionava.
    """
    deteccao = texto if texto else _texto_do_pdf(caminho)
    try:
        if _parece_fatura(deteccao):
            return (_TIPO_FATURA, 0.0)
    except Exception:
        pass
    if texto is None:
        return _classificar_sem_patch(caminho)
    return _classificar_sem_patch(caminho, texto)

# === fim do patch ==========================================================
'''.replace("__TIPO__", TIPO_ALVO)

proposto = fonte.rstrip("\n") + "\n" + BLOCO + "\n"

try:
    compile(proposto, str(ALVO), "exec")
except SyntaxError as e:
    raise SystemExit("proposta invalida, nada gravado: linha %s: %s"
                     % (e.lineno, e.msg))

# ------------------------------------------------------------------ arquivos de teste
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

faturas, outros = [], []
for r in regs:
    p = Path(r["caminho_comp_cliente"])
    if not p.is_file():
        continue
    eh = (r.get("instituicao_comprovante") == "FATURA DA JADLOG"
          or (r.get("layout_comprovante") or "").lower() == "fatura"
          or re.search(r"invoice|fatura", p.name, re.I))
    (faturas if eh else outros).append(p)

if not faturas:
    for p in Path(".").rglob("*.pdf"):
        if re.search(r"invoice|fatura", p.name, re.I):
            faturas.append(p)

outros = [p for p in outros if p not in faturas][:10]

print("=" * 78)
print("PATCH FATURA - v2 (teste diferencial)")
print("=" * 78)
print("  arquivo        : %s (%.1f KB)" % (ALVO, ALVO.stat().st_size / 1024))
print("  tipo devolvido : %s" % TIPO_ALVO)
print("  faturas p/ teste    : %d" % len(faturas))
print("  nao faturas p/ teste: %d" % len(outros))

# ------------------------------------------------------------------ executa os dois
ns_original = {"__name__": "dc_original", "__file__": str(ALVO)}
ns_patch = {"__name__": "dc_patch", "__file__": str(ALVO)}
try:
    exec(compile(fonte, str(ALVO), "exec"), ns_original)
    exec(compile(proposto, str(ALVO), "exec"), ns_patch)
except Exception:
    traceback.print_exc()
    raise SystemExit("o codigo nao executou em memoria. nada gravado.")

fn_original = ns_original["classificar"]
fn_patch = ns_patch["classificar"]

print()
print("=" * 78)
print("FATURAS: original x patch")
print("=" * 78)
falhas_fatura = 0
for p in faturas[:6]:
    try:
        antes = rotulo(fn_original(p))
    except Exception as e:
        antes = "ERRO: %s" % type(e).__name__
    try:
        depois = rotulo(fn_patch(p))
    except Exception as e:
        depois = "ERRO: %s" % type(e).__name__
    ok = depois == TIPO_ALVO
    falhas_fatura += 0 if ok else 1
    print("  %-42s %-24s -> %-24s %s"
          % (p.name[:42], antes[:24], depois[:24], "OK" if ok else "FALHOU"))

print()
print("=" * 78)
print("NAO FATURAS: nada pode mudar")
print("=" * 78)
mudou = 0
for p in outros:
    try:
        antes = rotulo(fn_original(p))
    except Exception as e:
        antes = "ERRO: %s" % type(e).__name__
    try:
        depois = rotulo(fn_patch(p))
    except Exception as e:
        depois = "ERRO: %s" % type(e).__name__
    igual = antes == depois
    mudou += 0 if igual else 1
    print("  %-42s %-24s -> %-24s %s"
          % (p.name[:42], antes[:24], depois[:24],
             "OK" if igual else "REGRESSAO"))

print()
print("=" * 78)
print("RESULTADO")
print("=" * 78)
print("  faturas que nao viraram desconhecido : %d" % falhas_fatura)
print("  nao faturas que mudaram de resultado : %d" % mudou)

aprovado = falhas_fatura == 0 and mudou == 0
if not aprovado and not FORCAR:
    print()
    print("  PARADO. Nada foi gravado.")
    print("  Regressao em nao fatura significa que o regex esta largo.")
    print("  Fatura que nao mudou significa que o regex nao a alcanca.")
    raise SystemExit(1)

if not APLICAR:
    print()
    print("  DRY-RUN. Nada foi gravado.")
    print("  aplicar: python patch_fatura_classifier_v2.py --aplicar")
    raise SystemExit(0)

# ------------------------------------------------------------------ grava
pasta = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
pasta.mkdir(parents=True, exist_ok=True)
backup = pasta / ALVO.name
shutil.copy2(ALVO, backup)
if not backup.is_file() or backup.stat().st_size != ALVO.stat().st_size:
    raise SystemExit("backup nao conferiu. nada alterado.")

ALVO.write_bytes(((b"\xef\xbb\xbf" if tinha_bom else b"")
                  + proposto.encode("utf-8")))

for m in [k for k in list(sys.modules) if k == "document_classifier"]:
    del sys.modules[m]
try:
    real = importlib.import_module("document_classifier")
    fn = real.classificar
except Exception:
    traceback.print_exc()
    shutil.copy2(backup, ALVO)
    raise SystemExit("import falhou apos gravar; arquivo revertido.")

print()
print("=" * 78)
print("APLICADO")
print("=" * 78)
print("  backup : %s" % backup.resolve())

falhas = 0
for p in faturas[:6]:
    r = rotulo(fn(p))
    ok = r == TIPO_ALVO
    falhas += 0 if ok else 1
    print("    fatura  %-38s -> %-22s %s" % (p.name[:38], r[:22], "OK" if ok else "FALHOU"))
for p in outros:
    r = rotulo(fn(p))
    ok = r == rotulo(fn_original(p))
    falhas += 0 if ok else 1
    print("    outro   %-38s -> %-22s %s" % (p.name[:38], r[:22], "OK" if ok else "MUDOU"))

if falhas:
    shutil.copy2(backup, ALVO)
    print()
    print("  %d falha(s) apos gravar. Arquivo revertido." % falhas)
    raise SystemExit(1)

print()
print("  OK. Fatura nao sai mais como comprovante; nada mais mudou.")
print()
print("  rollback:")
print('    copy "%s" "%s"' % (backup.resolve(), ALVO.resolve()))
