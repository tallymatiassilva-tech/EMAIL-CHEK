import inspect
import re
from pathlib import Path

import pdf_reader as pr

for n in ("_buscar_autenticacao", "_buscar_nome_pagador"):
    f = getattr(pr, n, None)
    if f:
        print(f"\n### {n} (linha {f.__code__.co_firstlineno})\n{inspect.getsource(f)}")

for n in sorted(dir(pr)):
    if n.isupper() and ("AUTENT" in n or "NOME" in n):
        print(f"\n### {n} = {getattr(pr, n)!r}")

BASE = Path(r"data\Reembolsos\18106900545290")
TIPOS = {
    "Comprovante Jadlog.pdf": "COMPROVANTE_REEMBOLSO",
    "GILSON J C AZEVEDO1.pdf": "GUIA_FISCAL",
    "GILSON J C AZEVEDO2.pdf": "COMPROVANTE_JADLOG",
}

print("\n" + "=" * 70)
for arq, tipo in TIPOS.items():
    p = BASE / arq
    if not p.is_file():
        print(f"[!] {arq} nao encontrado")
        continue
    d = pr.extrair_por_tipo(p, tipo)
    est = d.get("estados") or {}
    print(f"\n--- {arq} ({tipo}) conf={d.get('confianca')} completo={d.get('completo')}")
    for c in sorted(est):
        print(f"   {str(est[c]):18} {c:24} = {d.get(c)}")
    print("   NAO LIDOS:", [c for c, e in est.items() if e == "nao_lido"] or "nenhum")

    print("   DADOS NO TEXTO SEM CAMPO:")
    texto = d.get("texto") or ""
    usados = " ".join(
        str(v) for k, v in d.items() if v and k not in ("texto", "_rotulos", "estados")
    )
    pat = re.compile(
        r"(?:R\$|RS)\s*\d[\d.,]*"
        r"|\d{2}[./]\d{2}[./]\d{2,4}"
        r"|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}"
        r"|[A-F0-9]{2}(?:\.[A-F0-9]{2,4}){2,}"
    )
    for i, l in enumerate(texto.splitlines()):
        achados = [m.strip() for m in pat.findall(l) if m.strip() and m.strip() not in usados]
        if achados:
            print(f"     {i:3} | {l}")
