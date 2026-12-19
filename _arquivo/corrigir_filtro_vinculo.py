from pathlib import Path

alvo = Path("vincular_comprovante.py")
if not alvo.is_file():
    raise SystemExit("ABORTADO: rode primeiro o bloco que cria vincular_comprovante.py")

src = alvo.read_text(encoding="utf-8-sig")
antigo = 'ASSINATURA = ("~wrd", "image00")'
novo = 'ASSINATURA = ("~wrd",)  # image00 fora: o comprovante chega como image003.jpg'

if novo in src:
    print("ja estava corrigido")
elif antigo in src:
    alvo.write_text(src.replace(antigo, novo, 1), encoding="utf-8")
    print("filtro corrigido")
else:
    print("ATENCAO: nao achei a linha de ASSINATURA. Confira o arquivo manualmente.")

print()
print("linha atual:")
for l in alvo.read_text(encoding="utf-8-sig").splitlines():
    if l.startswith("MIN_BYTES") or l.startswith("ASSINATURA"):
        print("   ", l)
