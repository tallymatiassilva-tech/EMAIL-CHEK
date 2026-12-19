"""Liga pix_mercadopago no pdf_reader: data, id_transacao, nome_pagador.

FORMATO CONFIRMADO
  O banco usa DD/MM/AAAA (398 de 400 valores em data_vencimento). O
  modulo devolve nesse formato por padrao, entao a comparacao de datas
  por texto continua correta.

ONDE ENTRA
  Logo depois do If que ja chama _data_extenso como fallback de
  data_reembolso. Tres blocos guardados por try/except.

O QUE NAO FAZ
  Nao toca em valor_reembolso. O OCR devolveu '13', '13º' e '13º?' em
  nove combinacoes testadas: nao ha valor recuperavel, e continuar None
  e o comportamento correto.

USO
  python patch_pix.py            # mostra
  python patch_pix.py --aplicar  # grava, com backup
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
ALVO = Path("pdf_reader.py")
MOD = Path("pix_mercadopago.py")


def linha(c="-", n=72):
    print(c * n)


if not MOD.is_file():
    sys.exit("pix_mercadopago.py nao encontrado. Rode o bloco anterior.")

if not ALVO.is_file():
    sys.exit("pdf_reader.py nao encontrado")

orig = ALVO.read_text(encoding="utf-8-sig")
linhas = orig.splitlines()
arv = ast.parse(orig)

print()
linha("=")
print("1. CHAVES EXISTEM NO EXTRATOR?")
linha("=")
ok_chaves = True
for chave in ('"data_reembolso"', '"id_transacao"', '"nome_pagador"'):
    tem = chave in orig
    print("  %-18s %s" % (chave, "ok" if tem else "AUSENTE"))
    if not tem:
        ok_chaves = False
if not ok_chaves:
    sys.exit("\n  O extrator nao cria essas chaves. Patch abortado.")

print()
linha("=")
print("2. LOCALIZACAO")
linha("=")

if "_mp_data" in orig:
    print("  ja aplicado (_mp_data presente). Nada a fazer.")
    raise SystemExit(0)

alvo = None
for n in ast.walk(arv):
    if not isinstance(n, ast.If):
        continue
    for sub in ast.walk(n):
        if (isinstance(sub, ast.Call)
                and getattr(sub.func, "id", "") == "_data_extenso"):
            alvo = n
            break
    if alvo:
        break

if alvo is None:
    print("  nao achei o If com _data_extenso. Nada gravado.")
    raise SystemExit(1)

print("  bloco de data: linhas %d-%d" % (alvo.lineno, alvo.end_lineno))
for k in range(alvo.lineno - 1, alvo.end_lineno):
    print("    | %s" % linhas[k][:76])

ind = " " * alvo.col_offset

NOVO = [
    "",
    ind + "# Comprovante de Pix: data com mes por extenso ENTRE BARRAS,",
    ind + "# id_transacao e nome_pagador. Formato DD/MM/AAAA, igual ao banco.",
    ind + 'if campos.get("data_reembolso") is None:',
    ind + "    try:",
    ind + "        from pix_mercadopago import data_extenso as _mp_data",
    ind + "        _mp_val = _mp_data(texto)",
    ind + "    except Exception:",
    ind + "        _mp_val = None",
    ind + "    if _mp_val:",
    ind + '        campos["data_reembolso"] = _mp_val',
    ind + '        rotulo_log["data_reembolso"] = "mes_por_extenso"',
    ind + 'if not campos.get("id_transacao"):',
    ind + "    try:",
    ind + "        from pix_mercadopago import id_transacao as _mp_id",
    ind + '        campos["id_transacao"] = _mp_id(texto)',
    ind + "    except Exception:",
    ind + "        pass",
    ind + 'if not campos.get("nome_pagador"):',
    ind + "    try:",
    ind + "        from pix_mercadopago import nome_pagador as _mp_nome",
    ind + '        campos["nome_pagador"] = _mp_nome(texto)',
    ind + "    except Exception:",
    ind + "        pass",
]

fim = alvo.end_lineno
novas = linhas[:fim] + NOVO + linhas[fim:]
novo = "\n".join(novas) + ("\n" if orig.endswith("\n") else "")

print()
linha("=")
print("3. DEPOIS")
linha("=")
for k in range(fim - 1, min(fim + len(NOVO), len(novas))):
    print("%4d |%s" % (k + 1, novas[k][:76]))

print()
linha("=")
print("4. VALIDACAO")
linha("=")
try:
    ast.parse(novo)
    print("  sintaxe                 : ok")
except SyntaxError as e:
    print("  sintaxe                 : ERRO linha %s: %s" % (e.lineno, e.msg))
    raise SystemExit("NAO GRAVADO")

for rot, cond in (
    ("data por mes extenso", "if _mp_val:" in novo),
    ("id_transacao", "_mp_id(texto)" in novo),
    ("nome_pagador", "_mp_nome(texto)" in novo),
    ("tres blocos guardados", novo.count("except Exception:") >= 3),
    ("chave de data unica",
     novo.count('campos["data_reembolso"]')
     == orig.count('campos["data_reembolso"]') + 1),
    ("nao toca em valor",
     novo.count('campos["valor_reembolso"]')
     == orig.count('campos["valor_reembolso"]')),
):
    print("  %-23s: %s" % (rot, "ok" if cond else "FALHOU"))
    if not cond:
        raise SystemExit("NAO GRAVADO")

depois = "\n".join(linhas[fim:])
print("  %-23s: %s" % ("estados calculados depois",
                       "sim" if "estados" in depois else "NAO <-- me avise"))
print()
print("  linhas: %d -> %d" % (len(linhas), len(novas)))

if not APLICAR:
    print()
    print("dry-run: nada gravado. Para aplicar:")
    print("  python patch_pix.py --aplicar")
    raise SystemExit(0)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
bak = ALVO.with_suffix(".py.bak_pix_%s" % stamp)
shutil.copy2(ALVO, bak)
ALVO.write_text(novo, encoding="utf-8")
print()
print("GRAVADO. Backup: %s" % bak.name)
