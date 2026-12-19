"""Estrutura real da tabela de sinais do classificador.

POR QUE
    1. A linha ancora '"pix enviado"' aparece 2 vezes - o patch abortou
       (corretamente) em vez de escolher uma.
    2. Preciso saber a qual bloco cada ocorrencia pertence, para o sinal
       novo cair no lado do cliente.
    3. A direcao do pagamento decide entre COMPROVANTE_JADLOG e
       COMPROVANTE_REEMBOLSO. No comprovante BB o cliente e o Debitado e
       a Jadlog e o Creditado: se a direcao olhar so a presenca da palavra
       Jadlog, classifica errado.

Saida limitada de proposito.
Somente leitura.
"""
import re
from pathlib import Path

ALVO = Path("document_classifier.py")
linhas = ALVO.read_text(encoding="utf-8-sig", errors="ignore").splitlines()


def container(i):
    """Nome do bloco que contem a linha i."""
    for j in range(i, -1, -1):
        m = re.match(r"^(def|class)\s+(\w+)", linhas[j])
        if m:
            return "%s %s" % (m.group(1), m.group(2))
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{", linhas[j])
        if m:
            return "dict %s" % m.group(1)
        m = re.match(r"^(SINAIS|PESOS|ROTULOS)\w*\s*=", linhas[j])
        if m:
            return "dict " + m.group(1)
    return "?"


print("=" * 70)
print("1. DICTS DE SINAIS NO MODULO")
print("=" * 70)
for i, l in enumerate(linhas):
    if re.match(r"^[A-Z][A-Z0-9_]*\s*=\s*\{", l):
        # conta as chaves ate fechar
        prof = 0
        chaves = 0
        for k in range(i, min(i + 200, len(linhas))):
            prof += linhas[k].count("{") - linhas[k].count("}")
            chaves += len(re.findall(r'"[^"]+"\s*:', linhas[k]))
            if prof <= 0 and k > i:
                break
        print("  L%-5d %-34s %2d chave(s)" % (i + 1, l.split("=")[0].strip(), chaves))

print()
print("=" * 70)
print("2. CADA OCORRENCIA DA LINHA ANCORA")
print("=" * 70)
for i, l in enumerate(linhas):
    if not re.search(r'"pix enviado"', l):
        continue
    print()
    print("  L%d  -> pertence a: %s" % (i + 1, container(i)))
    for k in range(max(0, i - 9), min(len(linhas), i + 11)):
        marca = ">>" if k == i else "  "
        t = linhas[k].rstrip()
        if t.strip():
            print("  %s%4d | %s" % (marca, k + 1, t[:72]))

print()
print("=" * 70)
print("3. FUNCAO QUE DECIDE A DIRECAO")
print("=" * 70)
for i, l in enumerate(linhas):
    if re.search(r"def\s+\w*(direc|direç|orient)", l, re.I):
        print("  L%d: %s" % (i + 1, l.strip()))
        for k in range(i + 1, min(i + 34, len(linhas))):
            if linhas[k].strip():
                print("     %s" % linhas[k].rstrip()[:74])
        break
else:
    print("  nenhuma funcao com 'direcao' no nome")
    for i, l in enumerate(linhas):
        if re.search(r"pagadora|recebedora|Jadlog pagadora", l, re.I):
            print("  L%-5d %s" % (i + 1, l.strip()[:74]))

print()
print("=" * 70)
print("4. ONDE O RETORNO DO TIPO ACONTECE")
print("=" * 70)
for i, l in enumerate(linhas):
    if re.search(r"return\s+TipoDoc\.(COMP_CLIENTE|COMP_JADLOG)", l):
        print("  L%-5d %s" % (i + 1, l.strip()[:74]))
