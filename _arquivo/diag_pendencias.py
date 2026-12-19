"""Diagnostico da aba de pendencias. LE SOMENTE. Nao altera nada."""
import json
import sys
import traceback
from collections import Counter

import config
import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def mod():
    for nome in ("pipeline_final", "pipeline", "main"):
        try:
            return __import__(nome)
        except Exception as e:
            print("  import %s falhou: %s" % (nome, e))
    return None


REV = getattr(config, "STATUS_EM_REVISAO", ())
print("STATUS_EM_REVISAO: tipo=%s" % type(REV).__name__)
print("valor: %r" % (REV,))

m = mod()
if m is None:
    print("\nnenhum modulo de pipeline importou. Nada mais a testar.")
    raise SystemExit

print("\nmodulo: %s" % m.__name__)

print("\n=== 1. listar_pendencias() ===")
try:
    itens = m.listar_pendencias()
    print("OK: %d pendencia(s)" % len(itens))
    for k, v in Counter(i.get("tipo_pendencia") for i in itens).items():
        print("   %-16s %d" % (k, v))
except Exception:
    print("FALHOU -> este e o erro da aba 2:")
    traceback.print_exc()

print("\n=== 2. contar_pendencias() ===")
try:
    print(m.contar_pendencias())
except Exception:
    print("FALHOU:")
    traceback.print_exc()

print("\n=== 3. remessa por remessa ===")
marc = ",".join("?" for _ in REV)
with db.cursor() as c:
    c.execute(
        "SELECT * FROM reembolsos WHERE status IN (%s) ORDER BY numero_remessa"
        % marc,
        tuple(REV),
    )
    regs = [dict(x) for x in c.fetchall()]
print("remessas em revisao: %d" % len(regs))

etapas = (
    "_pendencias_de_campo",
    "_pendencias_de_documento",
    "_pendencias_de_divergencia",
    "_pendencias_de_conciliacao",
)
falhas = []
for r in regs:
    rem = r.get("numero_remessa")
    bruto = r.get("campos_estado")
    est = {}
    if bruto:
        try:
            est = json.loads(bruto)
        except Exception as e:
            falhas.append((rem, "json campos_estado", repr(e),
                           str(bruto)[:100]))
            continue
    for nome in etapas:
        fn = getattr(m, nome, None)
        if fn is None:
            continue
        try:
            if nome == "_pendencias_de_campo":
                fn(r, est)
            else:
                fn(r)
        except Exception as e:
            falhas.append((rem, nome, repr(e), ""))

print("falhas: %d" % len(falhas))
for rem, etapa, erro, extra in falhas[:30]:
    print("  %-16s %-32s %s" % (rem, etapa, erro))
    if extra:
        print("     valor: %s" % extra)
if len(falhas) > 30:
    print("  ... e %d outras" % (len(falhas) - 30))

print("\n=== 4. campos numericos com valor nao numerico ===")
for campo in ("valor_guia", "valor_pago_jadlog",
              "valor_reembolso_cliente", "valor_reembolso_esperado"):
    ruins = []
    for r in regs:
        v = r.get(campo)
        if v is None or v == "":
            continue
        try:
            float(v)
        except (TypeError, ValueError):
            ruins.append((r.get("numero_remessa"), v))
    print("  %-26s %d suspeito(s)" % (campo, len(ruins)))
    for rem, v in ruins[:8]:
        print("     %s  %r" % (rem, v))
