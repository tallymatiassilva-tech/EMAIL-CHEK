"""PDF contra PDF: conflito real de nome e destino do vinculo.

LEITURA APENAS. Nao altera nada.

O QUE ESTE SCRIPT CORRIGE DOS ANTERIORES
    1. conferir_origem_vinculo.py conferia so UM dos tres caminhos por
       remessa (o primeiro na ordem guia -> comp_jadlog -> comp_cliente).
       Aqui os tres sao conferidos.
    2. aquele script limitava o md5 a 4 MB e devolvia a string "grande",
       o que rotulava arquivos grandes e DIFERENTES como identicos.
       Aqui o hash cobre o arquivo inteiro, em streaming.
    3. o agrupamento por ^(.*?)_(\\d+)$ transformava Screenshot_252 e
       Screenshot_253 em copias uma da outra. Aqui so conta como colisao
       de nome quando o ORIGINAL (sem sufixo) existe na pasta — que e o
       padrao que o importador cria ao encontrar nome repetido.
    4. imagens saem do relatorio. O foco e PDF contra PDF, porque e o
       formato que vira documento de negocio.

O QUE RESPONDE
    - o banco aponta para o original ou para uma copia _N, nos TRES caminhos
    - onde dois PDFs de conteudo DIFERENTE disputam o mesmo nome-base
    - em cada conflito, qual arquivo o banco escolheu e se era o original

USO
    python conflito_pdf.py
    python conflito_pdf.py --csv
"""
import csv
import hashlib
import re
import sys
from collections import defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import database as db

GRAVAR = "--csv" in sys.argv
COLUNAS = ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente")
ROTULO = {"caminho_guia": "guia",
          "caminho_comp_jadlog": "comp_jadlog",
          "caminho_comp_cliente": "comp_cliente"}
SUFIXO = re.compile(r"^(.*)_(\d+)$")
IGNORAR = {"__pycache__", ".git", "exportacoes", "_backups",
           "site-packages", ".venv", "venv"}


def md5_completo(p):
    """Hash do arquivo inteiro. Sem limite de tamanho, sem atalho."""
    h = hashlib.md5()
    with p.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def base_e_copia(stem):
    """Devolve (base, n) quando o nome e base_N. Senao (stem, None)."""
    m = SUFIXO.match(stem)
    if not m:
        return stem, None
    return m.group(1), int(m.group(2))


def mb(p):
    try:
        return round(p.stat().st_size / (1024 * 1024), 2)
    except Exception:
        return 0.0


# ---------------------------------------------------------------- coleta
with db.cursor() as c:
    c.execute("SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
              "caminho_comp_cliente FROM reembolsos ORDER BY numero_remessa")
    regs = [dict(r) for r in c.fetchall()]

pastas = {}
for r in regs:
    for col in COLUNAS:
        v = (r.get(col) or "").strip()
        if v and Path(v).parent.is_dir():
            pastas.setdefault(Path(v).parent, None)

raiz_candidata = None
todos = [(r.get(c) or "").strip() for r in regs for c in COLUNAS]
todos = [x for x in todos if x]
if todos:
    import os
    try:
        raiz_candidata = Path(os.path.commonpath(todos))
        if raiz_candidata.is_file() or raiz_candidata.suffix:
            raiz_candidata = raiz_candidata.parent
    except ValueError:
        raiz_candidata = None

print("=" * 80)
print("CONFLITO PDF x PDF  (leitura apenas)")
print("=" * 80)
print("  remessas no banco    : %d" % len(regs))
print("  pastas localizadas   : %d" % len(pastas))

aponta_copia = []      # banco aponta para _N, em qualquer dos tres caminhos
conflitos = []         # PDF x PDF com conteudo diferente
pdfs_vistos = 0

for r in regs:
    rem = r["numero_remessa"]

    # pasta: pela primeira coluna preenchida, senao pela raiz/remessa
    pasta = None
    for col in COLUNAS:
        v = (r.get(col) or "").strip()
        if v and Path(v).parent.is_dir():
            pasta = Path(v).parent
            break
    if pasta is None and raiz_candidata:
        cand = raiz_candidata / rem
        if cand.is_dir():
            pasta = cand
    if pasta is None:
        continue

    # ---- 1. o banco aponta para copia _N? (tres caminhos)
    for col in COLUNAS:
        v = (r.get(col) or "").strip()
        if not v:
            continue
        p = Path(v)
        base, n = base_e_copia(p.stem)
        if n is not None:
            aponta_copia.append({
                "remessa": rem,
                "campo": ROTULO[col],
                "arquivo": p.name,
                "existe": p.is_file(),
                "original_na_pasta": (pasta / (base + p.suffix)).is_file(),
                "base": base + p.suffix,
            })

    # ---- 2. conflito PDF x PDF
    pdfs = [x for x in pasta.iterdir()
            if x.is_file() and x.suffix.lower() == ".pdf"
            and not x.name.startswith(".")]
    pdfs_vistos += len(pdfs)
    if len(pdfs) < 2:
        continue

    grupos = defaultdict(list)
    for x in pdfs:
        b, n = base_e_copia(x.stem)
        grupos[(b.lower(), x.suffix.lower())].append(x)

    for (b, ext), itens in grupos.items():
        if len(itens) < 2:
            continue
        # trava 1: o original precisa existir. Sem isso, SICOOB_2026_03_11
        # e _12 seriam tratados como copias um do outro.
        original = [x for x in itens if base_e_copia(x.stem)[1] is None]
        if not original:
            continue
        hashes = {}
        for x in itens:
            try:
                hashes[x.name] = md5_completo(x)
            except Exception as e:
                hashes[x.name] = "ERRO:%s" % type(e).__name__
        distintos = set(hashes.values())
        if len(distintos) < 2:
            continue  # copias identicas: nao e conflito de conteudo

        usados = {}
        for col in COLUNAS:
            v = (r.get(col) or "").strip()
            if v and Path(v).parent == pasta:
                usados[ROTULO[col]] = Path(v).name
            else:
                usados[ROTULO[col]] = None

        usados_preenchidos = {k: x for k, x in usados.items() if x}
        algum_copia = any(base_e_copia(Path(x).stem)[1] is not None
                          for x in usados_preenchidos.values())
        usa_conteudo_original = all(
            hashes.get(x) == hashes.get(original[0].name, hashes.get(x))
            for x in usados_preenchidos.values()
        ) if usados_preenchidos else True

        conflitos.append({
            "remessa": rem,
            "base": original[0].name,
            "pasta": str(pasta),
            "arquivos": [(x.name, mb(x), hashes[x.name]) for x in itens],
            "origem_hash": hashes[original[0].name],
            "usados": usados,
            "algum_copia": algum_copia,
            "usa_conteudo_original": usa_conteudo_original,
        })

# ---------------------------------------------------------------- relatorio
print("  PDFs nas pastas      : %d" % pdfs_vistos)

print()
print("=" * 80)
print("1. O BANCO APONTA PARA COPIA _N  (tres caminhos conferidos)")
print("=" * 80)
print("  ocorrencias: %d" % len(aponta_copia))
if not aponta_copia:
    print()
    print("  Nenhuma. Em guia, comprovante Jadlog e comprovante do cliente,")
    print("  todo caminho gravado aponta para arquivo sem sufixo de copia.")
else:
    print()
    for a in aponta_copia:
        print("  %-16s %-13s %-40s existe=%s original_na_pasta=%s"
              % (a["remessa"], a["campo"], a["arquivo"][:40],
                 "S" if a["existe"] else "N",
                 "S" if a["original_na_pasta"] else "N"))

print()
print("=" * 80)
print("2. CONFLITO PDF x PDF  (mesmo nome-base, conteudo diferente)")
print("=" * 80)
print("  grupos: %d" % len(conflitos))

for c in conflitos:
    print()
    print("-" * 80)
    print("  %s   %s" % (c["remessa"], c["base"]))
    for nome, tamanho, h in c["arquivos"]:
        marca = ""
        for campo, usado in c["usados"].items():
            if usado == nome:
                marca += " <-%s" % campo
        eh_original = base_e_copia(Path(nome).stem)[1] is None
        print("    %-46s %6.2f MB  %s  %s%s"
              % (nome[:46], tamanho, h[:12],
                 "ORIGINAL" if eh_original else "copia   ", marca))
    if c["algum_copia"]:
        print("    ATENCAO: o banco usa uma copia _N, nao o original.")
    elif not c["usa_conteudo_original"]:
        print("    ATENCAO: o banco usa o original, mas o conteudo difere")
        print("             do arquivo base — revisar qual e o vigente.")
    else:
        print("    OK: o banco usa o original, que e a escolha esperada.")

print()
print("=" * 80)
print("3. VEREDITO")
print("=" * 80)
com_copia = [c for c in conflitos if c["algum_copia"]]
ambiguos = [c for c in conflitos if not c["usa_conteudo_original"]]
print("  caminhos gravados apontando para copia _N : %d" % len(aponta_copia))
print("  grupos PDF x PDF com conteudo diferente   : %d" % len(conflitos))
print("  conflitos onde o banco usa copia          : %d" % len(com_copia))
print("  conflitos com escolha ambigua             : %d" % len(ambiguos))
print()
if not conflitos and not aponta_copia:
    print("  Nada a corrigir. O vinculo caiu sempre no original e nao ha")
    print("  dois PDFs de conteudo diferente com o mesmo nome-base.")
elif ambiguos:
    print("  Reprocessar essas remessas pode trocar o documento escolhido.")
    print("  Confira cada grupo acima antes de qualquer reprocessamento.")
else:
    print("  Os conflitos sao de conteudo, mas o banco esta no original.")
    print("  Reprocessar mantem a escolha, porque _primeiro() ordena por")
    print("  nome e o original precede a copia.")

if GRAVAR and conflitos:
    destino = Path("_conflito_pdf.csv")
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["remessa", "base", "arquivo", "mb", "md5",
                    "original", "usado_como", "ambiguo"])
        for c in conflitos:
            for nome, tamanho, h in c["arquivos"]:
                usado = [k for k, v in c["usados"].items() if v == nome]
                w.writerow([c["remessa"], c["base"], nome, tamanho, h,
                            "SIM" if base_e_copia(Path(nome).stem)[1] is None
                            else "nao",
                            ",".join(usado) or "",
                            "SIM" if not c["usa_conteudo_original"] else "nao"])
    print()
    print("  csv: %s" % destino.resolve())

print()
print("fim. nada foi alterado.")
