"""Compara datas como data, nao como texto.

PROBLEMA
  As datas estao gravadas em DD/MM/YYYY como TEXT. Comparar strings
  nesse formato erra sempre que o dia vem antes: "05/01/2027" e menor
  que "20/12/2026" como texto, embora seja depois como data.

ALVOS
  pipeline.py
    - _pendencias_de_divergencia : pendencia falsa "reembolso antes"
    - _divergencias_legiveis     : texto de divergencia falso
  conciliation_engine.py
    - calcular_score             : perde ponto de data e cai p/ revisao
    - _ordenar_fifo              : escolhe o reembolso errado p/ quitar

NAO ALTERA
  o que esta gravado no banco. So a comparacao em memoria.

USO
  python patch_comparacao_datas.py            (mostra o diff)
  python patch_comparacao_datas.py --aplicar  (grava, com backup)
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

APLICAR = "--aplicar" in sys.argv

HELPER = '''

# Comparacao de data tolerante: aceita DD/MM/YYYY e ISO.
# As datas ficam gravadas como texto DD/MM/YYYY, o que faz "05/01/2027"
# aparecer como MENOR que "20/12/2026" numa comparacao de string.
def _dt(valor):
    """datetime de um valor de data, ou None."""
    if not valor:
        return None
    s = str(valor).strip()
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:10], fmt)
        except ValueError:
            continue
    return None
'''


def patch_pipeline(txt):
    """Insere _dt e troca as duas comparacoes de data."""
    mudancas = []

    if "_dt(" in txt and "def _dt(" in txt:
        return txt, [("ja aplicado", "helper _dt ja existe")]

    # 1) inserir o helper depois dos imports (antes de "log = get_logger")
    marca = "log = get_logger("
    if "def _dt(valor)" not in txt and marca in txt:
        i = txt.index(marca)
        txt = txt[:i] + HELPER.strip() + "\n\n\n" + txt[i:]
        mudancas.append(("helper", "_dt inserida antes de log = get_logger"))

    # 2) trocar a comparacao textual
    antigo = (
        '    data_pg = registro.get("data_pagamento_jadlog")\n'
        '    data_reemb = registro.get("data_reembolso_cliente")\n'
        '    if data_pg and data_reemb and data_reemb < data_pg:'
    )
    novo = (
        '    data_pg = registro.get("data_pagamento_jadlog")\n'
        '    data_reemb = registro.get("data_reembolso_cliente")\n'
        '    _pg, _rb = _dt(data_pg), _dt(data_reemb)\n'
        '    if _pg and _rb and _rb < _pg:'
    )
    n = txt.count(antigo)
    if n:
        txt = txt.replace(antigo, novo)
        mudancas.append(("comparacao", "%d ocorrencia(s) trocada(s)" % n))
    else:
        mudancas.append(("comparacao", "PADRAO NAO ENCONTRADO"))
    return txt, mudancas


def patch_conciliation(txt):
    """Troca o ponto de data no score e a ordenacao FIFO."""
    mudancas = []

    if "def _dt(valor)" not in txt:
        marca = "log = get_logger("
        if marca in txt:
            i = txt.index(marca)
            txt = txt[:i] + HELPER.strip() + "\n\n\n" + txt[i:]
            mudancas.append(("helper", "_dt inserida"))

    # score: comparacao de data
    antigo = (
        '    dj = (comp_jadlog or {}).get("data_pagamento_jadlog")\n'
        '    dc = (comp_cliente or {}).get("data_reembolso")\n'
        '    if dj and dc and dc >= dj:'
    )
    novo = (
        '    dj = (comp_jadlog or {}).get("data_pagamento_jadlog")\n'
        '    dc = (comp_cliente or {}).get("data_reembolso")\n'
        '    _dj, _dc = _dt(dj), _dt(dc)\n'
        '    if _dj and _dc and _dc >= _dj:'
    )
    n = txt.count(antigo)
    if n:
        txt = txt.replace(antigo, novo)
        mudancas.append(("score", "%d ocorrencia(s) trocada(s)" % n))
    else:
        mudancas.append(("score", "PADRAO NAO ENCONTRADO"))

    # FIFO: ordenacao por data
    antigo_fifo = (
        '        key=lambda r: (\n'
        '            r.get("data_pagamento_jadlog") or "9999-12-31",\n'
        '            r.get("id") or 0,\n'
        '        ),'
    )
    novo_fifo = (
        '        key=lambda r: (\n'
        '            _dt(r.get("data_pagamento_jadlog")) or datetime.max,\n'
        '            r.get("id") or 0,\n'
        '        ),'
    )
    n2 = txt.count(antigo_fifo)
    if n2:
        txt = txt.replace(antigo_fifo, novo_fifo)
        if "from datetime import datetime" not in txt:
            txt = txt.replace("from itertools import",
                              "from datetime import datetime\nfrom itertools import", 1)
            mudancas.append(("import", "from datetime import datetime"))
        mudancas.append(("fifo", "%d ocorrencia(s) trocada(s)" % n2))
    else:
        mudancas.append(("fifo", "PADRAO NAO ENCONTRADO"))

    return txt, mudancas


print("=" * 78)
print("PATCH: COMPARACAO DE DATA (%s)" % ("APLICAR" if APLICAR else "DRY-RUN"))
print("=" * 78)

planos = []
for nome, fn in (("pipeline.py", patch_pipeline),
                 ("conciliation_engine.py", patch_conciliation)):
    p = Path(nome)
    if not p.is_file():
        print()
        print("  %-24s NAO EXISTE" % nome)
        continue
    original = p.read_text(encoding="utf-8-sig")
    novo, mudancas = fn(original)
    print()
    print("  %s" % nome)
    for tipo, desc in mudancas:
        marca = "  " if "NAO ENCONTRADO" not in desc else "!!"
        print("    %s %-14s %s" % (marca, tipo, desc))
    if novo != original:
        planos.append((p, original, novo))
        print("    diff: %d caracteres a mais" % (len(novo) - len(original)))

print()
print("=" * 78)
if not planos:
    print("  nada a alterar.")
    print("fim.")
    raise SystemExit(0)

print("  ARQUIVOS QUE SERIAM ALTERADOS: %d" % len(planos))
for p, o, n in planos:
    print("    %s" % p)

if not APLICAR:
    print()
    print("  Nada foi gravado. Para aplicar:")
    print("    python patch_comparacao_datas.py --aplicar")
    print()
    print("  Depois, confirme que a divergencia de data zerou:")
    print("    python auditar_formato_datas.py")
    raise SystemExit(0)

from datetime import datetime as _now
stamp = _now.now().strftime("%Y%m%d_%H%M%S")
print()
for p, o, n in planos:
    bak = p.with_suffix(".py.bak_%s" % stamp)
    shutil.copy2(p, bak)
    p.write_text(n, encoding="utf-8")
    print("  %-26s gravado  | backup: %s" % (p.name, bak.name))

print()
print("  Aplicado. Rode: python auditar_formato_datas.py")
print("  Esperado: 'reembolso < pagamento (texto)' = 0")
