import pipeline, database as db

R = "18106900545290"
ORIG = db.buscar_por_remessa(R)["tributo"]

pipeline.aplicar_correcoes(R, {"tributo": "000000000"})
print("marca gravada :", db.buscar_por_remessa(R).get("campos_manuais"))

pipeline.reprocessar(R)
depois = db.buscar_por_remessa(R)["tributo"]
print("apos reprocessar:", depois, "(esperado 000000000)")
assert depois == "000000000", "O OCR sobrescreveu a correcao manual"

pipeline.limpar_campos_manuais(R)
pipeline.reprocessar(R)
final = db.buscar_por_remessa(R)["tributo"]
print("apos limpar    :", final, "(esperado " + ORIG + ")")
assert final == ORIG, "Nao voltou ao valor do PDF"

print()
print("OK: a correcao manual sobrevive ao reprocessar e sai quando voce limpa.")
