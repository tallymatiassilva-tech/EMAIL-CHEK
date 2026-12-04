import database as db

regs = db.listar()
print("registros:", len(regs))
if regs:
    r = regs[0]
    print("tipo      :", type(r).__name__)
    print("tem .get  :", hasattr(r, "get"))
    print("dias      :", r["dias_reembolso"])
