import pdf_reader as pr

src = open("pdf_reader.py", encoding="utf-8").read().split("\n")
print("bloco do calculo de confianca:\n")
for i in range(1555, min(1635, len(src))):
    print("%5d | %s" % (i + 1, src[i]))

print("\nconstantes com OBRIGAT no nome:")
for n in sorted(dir(pr)):
    if "OBRIGAT" in n.upper():
        print("  %s = %r" % (n, getattr(pr, n)))
