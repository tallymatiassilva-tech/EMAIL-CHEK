"""Separa copias duplicadas das pastas de remessa. MOVE para _quarentena/.

TRES TRAVAS, TODAS OBRIGATORIAS
  1. so considera duplicata quando o sha256 e IDENTICO
     (101 grupos tem mesmo nome e conteudo diferente: nome nao serve)
  2. so dentro da MESMA pasta de remessa
     (image.png repetido entre remessas e evidencia de cada uma)
  3. nunca toca em arquivo referenciado pelo banco
     (caminho_guia, caminho_comp_jadlog, caminho_comp_cliente)

ESCOLHA DO QUE FICA
  1o o arquivo que o banco referencia
  2o o de nome sem sufixo _N
  3o o mais antigo

O QUE E MOVIDO VAI PARA _quarentena/<remessa>/<nome>, com manifesto CSV.
Reversivel: copiar de volta. Nada e apagado.

DRY-RUN por padrao. --aplicar executa.
"""
import csv
import hashlib
import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv
TMP_PREFIXO = None

# ---------------------------------------------------------- raiz e banco
raiz = None
try:
    import config
    raiz = Path(getattr(config, "PASTA_ANEXOS_PADRAO"))
except Exception:
    pass
if raiz is None or not raiz.is_dir():
    for cand in (Path("data") / "Reembolsos", Path("Reembolsos"), Path("data")):
        if cand.is_dir():
            raiz = cand
            break
if raiz is None:
    raise SystemExit("pasta de remessas nao encontrada. rode na raiz do projeto")

dbs = sorted(Path(".").glob("*.db")) + sorted(Path("data").glob("*.db"))
if not dbs:
    raise SystemExit("nenhum .db encontrado. sem banco nao da para proteger os vinculos")

print("=" * 78)
print("ORIGEM")
print("=" * 78)
print("  pastas de remessa : %s" % raiz.resolve())
print("  banco(s)          : %s" % ", ".join(d.name for d in dbs))

# ---------------------------------------------------------- protegidos
protegidos = set()
for db_path in dbs:
    try:
        con = sqlite3.connect(str(db_path))
        con.row_factory = sqlite3.Row
        cur = con.execute("SELECT * FROM reembolsos")
        for row in cur:
            for col in ("caminho_guia", "caminho_comp_jadlog",
                        "caminho_comp_cliente"):
                try:
                    v = row[col]
                except (IndexError, KeyError):
                    continue
                if v:
                    try:
                        protegidos.add(Path(v).resolve())
                    except (OSError, ValueError):
                        pass
        con.close()
    except Exception as e:
        print("  aviso: %s ilegivel (%s)" % (db_path.name, e))

print("  arquivos protegidos pelo banco: %d" % len(protegidos))

# ---------------------------------------------------------- varredura
def sha(p):
    h = hashlib.sha256()
    try:
        with p.open("rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
    except OSError:
        return None
    return h.hexdigest()

SEM_SUFIXO = re.compile(r"^(.*?)(?:_\d+)?$")

print()
print("=" * 78)
print("VARREDURA")
print("=" * 78)

grupos = {}          # (remessa, hash) -> [paths]
suspeitos_nome = []  # mesmo nome-base, hash diferente
total_arquivos = 0
total_bytes = 0

for pasta in sorted(p for p in raiz.iterdir() if p.is_dir()):
    arquivos = [x for x in pasta.iterdir() if x.is_file()]
    total_arquivos += len(arquivos)
    por_base = {}
    for a in arquivos:
        try:
            total_bytes += a.stat().st_size
        except OSError:
            pass
        h = sha(a)
        if h:
            grupos.setdefault((pasta.name, h), []).append(a)
            base = SEM_SUFIXO.match(a.stem).group(1).lower()
            por_base.setdefault((base, a.suffix.lower()), set()).add(h)

    for (base, ext), hashes in por_base.items():
        if len(hashes) > 1:
            suspeitos_nome.append((pasta.name, base + ext, len(hashes)))

print("  arquivos nas pastas : %d" % total_arquivos)
print("  grupos por hash     : %d" % len(grupos))
print("  pastas com mesmo nome e conteudo diferente: %d (nao serao tocadas)"
      % len(suspeitos_nome))

# ---------------------------------------------------------- decidir
movidos = []
mantidos = 0
pulados_banco = 0
duplicados = 0


def chave_escolha(p, pasta):
    """Menor = fica."""
    if p.resolve() in protegidos:
        return (0, 0, 0)
    sem_sufixo = 1 if re.search(r"_\d+$", p.stem) else 0
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0
    return (1, sem_sufixo, mtime)


for (remessa, h), arquivos in grupos.items():
    if len(arquivos) < 2:
        mantidos += 1
        continue
    pasta = arquivos[0].parent
    arquivos.sort(key=lambda p: chave_escolha(p, pasta))
    fica = arquivos[0]

    for copia in arquivos[1:]:
        if copia.resolve() in protegidos:
            pulados_banco += 1
            continue
        duplicados += 1
        movidos.append({
            "remessa": remessa,
            "mantido": fica.name,
            "movido": copia.name,
            "sha256": h[:16],
            "bytes": copia.stat().st_size if copia.exists() else 0,
            "origem": str(copia),
        })

print()
print("=" * 78)
print("RESULTADO")
print("=" * 78)
print("  copias duplicadas a mover : %d" % duplicados)
print("  espaco recuperavel        : %.1f MB"
      % (sum(m["bytes"] for m in movidos) / 1024 / 1024))
print("  copias poupadas (banco as referencia): %d" % pulados_banco)
print()
print("  AMOSTRA (10 primeiros):")
for m in movidos[:10]:
    print("    %-18s move %-34s mantem %s"
          % (m["remessa"], m["movido"][:34], m["mantido"][:30]))

# ---------------------------------------------------------- aplicar
if not APLICAR:
    print()
    print("  DRY-RUN. Nada foi movido.")
    print("  aplicar: python limpar_duplicatas_pasta.py --aplicar")
    raise SystemExit(0)

if not movidos:
    print()
    print("  Nada a mover.")
    raise SystemExit(0)

quarentena = Path("_quarentena") / datetime.now().strftime("%Y%m%d_%H%M%S")
manifesto = Path("_limpeza_duplicatas.csv")
movidos_ok = 0
falhas = 0

for m in movidos:
    origem = Path(m["origem"])
    alvo = quarentena / m["remessa"] / origem.name
    alvo.parent.mkdir(parents=True, exist_ok=True)
    if alvo.exists():
        alvo = alvo.with_name("%s__%s" % (alvo.stem, m["sha256"][:8]) + alvo.suffix)
    try:
        shutil.move(str(origem), str(alvo))
        m["destino"] = str(alvo)
        movidos_ok += 1
    except Exception as e:
        m["destino"] = "FALHA: %s" % e
        falhas += 1

with manifesto.open("w", newline="", encoding="utf-8-sig") as fh:
    w = csv.DictWriter(fh, fieldnames=["remessa", "mantido", "movido",
                                       "sha256", "bytes", "origem", "destino"],
                       delimiter=";")
    w.writeheader()
    w.writerows(movidos)

print()
print("=" * 78)
print("APLICADO")
print("=" * 78)
print("  movidos para _quarentena/: %d" % movidos_ok)
print("  falhas                   : %d" % falhas)
print("  manifesto                : %s" % manifesto.resolve())
print()
print("  DESFAZER (um arquivo):")
print('    Import-Csv _limpeza_duplicatas.csv -Delimiter ";" |')
print('      ForEach-Object { Move-Item $_.destino $_.origem }')
print()
print("  Para apagar de vez, depois de conferir: Remove-Item _quarentena -Recurse")
