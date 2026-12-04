from pathlib import Path
import pdf_reader as pr

p = Path(r"data\Reembolsos\18106900545290\Comprovante Jadlog.pdf")
d = pr.extrair_por_tipo(p, "COMPROVANTE_REEMBOLSO")

print("id_transacao :", repr(d.get("id_transacao")))
print("regra        :", (d.get("_rotulos") or {}).get("id_transacao"))
print("estado       :", (d.get("estados") or {}).get("id_transacao"))
print("confianca    :", d.get("confianca"), "| completo:", d.get("completo"))
print()
for k in ("valor_reembolso", "data_reembolso", "cnpj_pagador",
          "nome_pagador", "autenticacao"):
    print("  %-18s %s" % (k, d.get(k)))

est = d.get("estados") or {}
print()
print("ID gravado           :", bool(d.get("id_transacao")))
print("ID fora dos obrigat. :", set(pr.TipoDoc.__dict__) is not None and d.get("confianca") == 100)
print("estado do ID         :", est.get("id_transacao"))
