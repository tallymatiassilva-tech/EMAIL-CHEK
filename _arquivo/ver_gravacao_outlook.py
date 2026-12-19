"""Mostra como o outlook_reader grava anexo e resolve nome repetido.

LEITURA APENAS. Nao importa o modulo (evita abrir COM do Outlook).
"""
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ALVO = Path("outlook_reader.py")
if not ALVO.is_file():
    raise SystemExit("outlook_reader.py nao encontrado.")

texto = ALVO.read_text(encoding="utf-8-sig", errors="ignore")
linhas = texto.splitlines()

print("=" * 76)
print("OUTLOOK_READER: %d linhas, %.1f KB" % (len(linhas), ALVO.stat().st_size / 1024))
print("=" * 76)

SINAIS = ["SaveAsFile", "shutil", "copy2", "copyfile", "exists(", "_%d",
          "_%s", "sufixo", "while ", "md5", "hashlib", "mkdir"]
achados = {}
for i, l in enumerate(linhas, 1):
    for s in SINAIS:
        if s in l:
            achados.setdefault(s, []).append((i, l.strip()))

for s in SINAIS:
    if s not in achados:
        print("  %-12s NAO APARECE" % s)
        continue
    print("  %-12s %d ocorrencia(s)" % (s, len(achados[s])))
    for n, l in achados[s][:4]:
        print("       %4d | %s" % (n, l[:88]))

# blocos de funcao que tocam em gravacao
print()
print("=" * 76)
print("FUNCOES QUE GRAVAM ANEXO")
print("=" * 76)
blocos = re.split(r"(?m)^def\s+", texto)
for b in blocos[1:]:
    nome = b.split("(")[0].strip()
    corpo = b
    if any(x in corpo for x in ("SaveAsFile", "shutil", "exists(")):
        print()
        print("-" * 76)
        print("  def %s" % nome)
        for l in corpo.splitlines():
            if any(x in l for x in ("SaveAsFile", "exists", "while", "sufixo",
                                    "mkdir", "_%d", "copy", "return")):
                print("    | %s" % l.strip()[:90])
print()
print("fim. nada foi alterado.")
