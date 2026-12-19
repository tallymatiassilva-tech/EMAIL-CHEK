"""Classifica cada .py do projeto: ESSENCIAL, SCRIPT AVULSO ou APAGAR.

COMO DECIDE
    1. raizes = arquivos que rodam por si (app.py, main.py, tela_revisar.py,
       menu_console.py, coletar.py)
    2. segue os imports dessas raizes, em cascata, e monta o conjunto
       ALCANCAVEL - e isso que o app realmente executa
    3. tudo que esta fora do ALCANCAVEL e script avulso (diagnostico,
       patch, teste, correcao pontual)
    4. dentro do avulso, marca APAGAR quando:
         - e patch_*.py cujo marcador ja esta no arquivo alvo
         - e copia de outro arquivo (mesmo tamanho e mesmo inicio)
         - é versao antiga (nome com v2/v3/v4 mas o modulo base existe)
    5. --csv grava a planilha de revisao

NAO APAGA NADA. So classifica e imprime.

USO
    python revisar_arquivos.py
    python revisar_arquivos.py --csv
"""
import hashlib
import re
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

GRAVAR = "--csv" in sys.argv
RAIZES = ["app.py", "main.py", "tela_revisar.py", "menu_console.py",
          "coletar.py"]

IMP = re.compile(r"(?m)^\s*(?:import\s+([\w.]+)|from\s+([\w.]+)\s+import)")
PY = sorted(Path(".").glob("*.py"))
NOMES = {p.stem: p for p in PY}


def imports_de(p):
    try:
        t = p.read_text(encoding="utf-8-sig", errors="ignore")
    except Exception:
        return set()
    achados = set()
    for m in IMP.finditer(t):
        mod = (m.group(1) or m.group(2) or "").split(".")[0]
        if mod in NOMES:
            achados.add(mod)
    return achados


def assinatura(p):
    try:
        b = p.read_bytes()
    except Exception:
        return ("", 0)
    return (hashlib.md5(b[:400]).hexdigest(), len(b))


# ---------------------------------------------------------------- 1. nucleo
print("=" * 78)
print("1. NUCLEO: O QUE O APP IMPORTA (cascata a partir das raizes)")
print("=" * 78)

fila = [r for r in RAIZES if (Path(r)).is_file()]
nucleo = set(Path(r).stem for r in fila)
processados = set()

while fila:
    atual = Path(fila.pop())
    if atual.stem in processados:
        continue
    processados.add(atual.stem)
    for dep in imports_de(atual):
        nucleo.add(dep)
        if dep not in processados:
            fila.append(NOMES[dep])

print("  raizes encontradas: %s"
      % ", ".join(sorted(Path(r).name for r in RAIZES if Path(r).is_file())))
print("  modulos no nucleo : %d" % len(nucleo))
for nome in sorted(nucleo):
    p = NOMES[nome]
    print("    %-28s %5.1f KB" % (p.name, p.stat().st_size / 1024))

# ---------------------------------------------------------------- 2. avulsos
print()
print("=" * 78)
print("2. FORA DO NUCLEO: SCRIPT AVULSO")
print("=" * 78)

fora = [p for p in PY if p.stem not in nucleo]
print("  arquivos fora do nucleo: %d" % len(fora))

# quem importa quem, para detectar orfao
importado_por = Counter()
for p in PY:
    for dep in imports_de(p):
        importado_por[dep] += 1

# assinaturas para detectar copia
sigs = {}
for p in PY:
    sigs.setdefault(assinatura(p), []).append(p)

# marcadores de patch ja aplicado
marcadores = {
    "patch_fatura_classifier": "PATCH FATURA (adapta)",
    "patch_coletar_dedup": "PATCH DEDUP COLETAR (adapta)",
    "patch_chave_widget": "PATCH CHAVE WIDGET (adapta)",
}


def patch_ja_aplicado(p):
    """O patch que este script escreve ja esta no alvo?"""
    txt = p.read_text(encoding="utf-8-sig", errors="ignore")
    if "(adapta)" not in txt:
        return False
    # procura o nome do modulo alvo mencionado no proprio patch
    for alvo in NOMES.values():
        if alvo.name in txt and alvo.name != p.name:
            corpo = alvo.read_text(encoding="utf-8-sig", errors="ignore")
            for marca in marcadores.values():
                if marca in corpo:
                    return True
    return False


verde, vermelho, amarelo = [], [], []
for p in fora:
    motivos = []
    # copia exata de outro arquivo
    irmaos = [x for x in sigs.get(assinatura(p), []) if x != p]
    if irmaos:
        motivos.append("copia de %s" % irmaos[0].name)
    # patch ja aplicado no alvo
    if p.name.startswith("patch_") and patch_ja_aplicado(p):
        motivos.append("patch ja aplicado no alvo")
    # versao antiga de um modulo do nucleo
    m = re.match(r"^(\w+?)_?(?:final_?)?v\d+$", p.stem)
    if m and m.group(1) in nucleo:
        motivos.append("versao antiga de %s.py" % m.group(1))
    # ninguem importa e ele tambem nao importa ninguem do nucleo
    if importado_por.get(p.stem, 0) == 0 and not (imports_de(p) & nucleo):
        motivos.append("ninguem usa e nao usa o nucleo")

    if any("copia" in x or "patch ja aplicado" in x or "versao antiga" in x
           for x in motivos):
        vermelho.append((p, motivos))
    elif motivos:
        amarelo.append((p, motivos))
    else:
        verde.append((p, []))

print()
print("  MANTER (fora do nucleo, mas com funcao): %d" % len(verde))
for p, _ in verde:
    print("    %-40s %5.1f KB" % (p.name, p.stat().st_size / 1024))

print()
print("  REVISAR (provavelmente inutil, mas confira): %d" % len(amarelo))
for p, motivos in amarelo:
    print("    %-40s %s" % (p.name, "; ".join(motivos)))

print()
print("  CANDIDATO A APAGAR: %d" % len(vermelho))
for p, motivos in vermelho:
    print("    %-40s %s" % (p.name, "; ".join(motivos)))

# ---------------------------------------------------------------- 3. resumo
print()
print("=" * 78)
print("3. RESUMO")
print("=" * 78)
print("  nucleo do app (NUNCA apagar) : %2d arquivos" % len(nucleo))
print("  scripts uteis a manter       : %2d" % len(verde))
print("  a revisar                    : %2d" % len(amarelo))
print("  candidatos a apagar          : %2d" % len(vermelho))
print("  total                        : %2d" % len(PY))

if GRAVAR:
    import csv
    destino = Path("_revisao_arquivos.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["arquivo", "kb", "classe", "motivo"])
        for nome in sorted(nucleo):
            p = NOMES[nome]
            w.writerow([p.name, round(p.stat().st_size / 1024, 1),
                        "NUCLEO", "importado pelo app"])
        for p, _ in verde:
            w.writerow([p.name, round(p.stat().st_size / 1024, 1),
                        "MANTER", "script avulso com funcao"])
        for p, motivos in amarelo:
            w.writerow([p.name, round(p.stat().st_size / 1024, 1),
                        "REVISAR", "; ".join(motivos)])
        for p, motivos in vermelho:
            w.writerow([p.name, round(p.stat().st_size / 1024, 1),
                        "APAGAR", "; ".join(motivos)])
    print()
    print("  csv: %s" % destino.resolve())

print()
print("fim. nada foi apagado nem alterado.")
