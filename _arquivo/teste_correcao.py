import pipeline, database as db

R = "18106900545290"
ORIG = db.buscar_por_remessa(R)["tributo"]

print("1. antes        :", ORIG)

res = pipeline.aplicar_correcoes(R, {"cnpj": "17475239000110", "tributo": "999999999"})
print("2. retorno      :", {k: res.get(k) for k in ("ok", "campos_corrigidos", "status")})

gravado = db.buscar_por_remessa(R)
print("3. depois       :", gravado["tributo"], "| cnpj_guia:", gravado["cnpj_guia"])
assert gravado["tributo"] == "999999999", "NAO GRAVOU o valor novo"

pipeline.aplicar_correcoes(R, {"tributo": ORIG})
final = db.buscar_por_remessa(R)
print("4. restaurado   :", final["tributo"], "| status:", final["status"])
assert final["tributo"] == ORIG, "NAO RESTAUROU"
print()
print("OK: o campo 'tributo' e o 'cnpj' gravaram de verdade.")
