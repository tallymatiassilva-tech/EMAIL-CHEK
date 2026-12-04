from pathlib import Path
from pdf_reader import extrair_por_tipo

alvo = Path(r"data\Reembolsos\18106900545290\Comprovante Jadlog.pdf")
d = extrair_por_tipo(alvo, "COMPROVANTE_REEMBOLSO")

print("confianca:", d.get("confianca"), "| completo:", d.get("completo"), "\n")
for k, v in d.items():
    if k in ("texto", "_rotulos", "estados"):
        continue
    print(f"  {k:20} {v}")

print("\n--- qual regra venceu ---")
for c, r in (d.get("_rotulos") or {}).items():
    print(f"  {c:20} {r}")
