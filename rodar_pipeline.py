import json
from pathlib import Path
import pipeline

pasta = Path(r"data\Reembolsos\18106900545290")
print("pasta existe:", pasta.is_dir())
print("documentos:", [p.name for p in sorted(pasta.glob("*.pdf"))])
print()

res = pipeline.processar_remessa(pasta, "18106900545290")
print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
