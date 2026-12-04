"""Dump dos blocos do patch e contagem exata por chave de campos_estado.

1. Mostra os blocos que decidem reprovacao em pdf_reader.py e pipeline.py,
   para o patch ter ancora confirmada.
2. Lista as chaves reais de campos_estado, que e onde minha correspondencia
   por substring errava.
3. Conta, por chave exata, quantas INCOMPLETA falham em valor e em data,
   e quantas estao dentro de comprovante compartilhado (nao reprocessaveis).

Somente leitura.
"""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

TOL = 0.02


def bloco(arquivo, de, ate):
    p = Path(arquivo)
    print("=" * 78)
    print("%s  L%d-%d" % (arquivo, de, ate))
    print("=" * 78)
    if not p.is_file():
        print("  arquivo nao encontrado")
        print()
        return
    linhas = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    for i in range(max(0, de - 1), min(ate, len(linhas))):
        print("%5d | %s" % (i + 1, linhas[i]))
    print()


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


def num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


print("### 1. BLOCOS QUE DECIDEM REPROVACAO ###")
print()
bloco("pdf_reader.py", 1100, 1130)
bloco("pdf_reader.py", 1685, 1730)
bloco("pipeline.py", 235, 315)
bloco("pipeline.py", 1180, 1200)

print()
print("### 2. CHAVES REAIS DE campos_estado ###")
print()

chaves = Counter()
exemplos = []
for reg in db.listar():
    bruto = reg.get("campos_estado")
    if not bruto:
        continue
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            continue
    if not isinstance(bruto, dict):
        continue
    for k in bruto:
        chaves[str(k)] += 1
    if len(exemplos) < 4 and reg.get("status") == "INCOMPLETA":
        exemplos.append((reg.get("numero_remessa"), reg.get("caminho_comp_cliente"),
                         list(bruto.keys())))

print("  chaves distintas:", len(chaves))
print("  mais frequentes:")
for k, n in chaves.most_common(10):
    print("    %3d  %s" % (n, k[:96]))

print()
print("  exemplo de mapeamento remessa -> chave(s):")
for remessa, caminho, ks in exemplos:
    print("    %s" % remessa)
    print("      caminho :", Path(str(caminho)).name[:60])
    print("      chaves  :", [k[:44] for k in ks][:3])

print()
print("### 3. CONTAGEM EXATA POR CHAVE COMPLETA ###")
print()

grupos = defaultdict(list)
for reg in db.listar():
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue
    arq = resolver(caminho, reg.get("numero_remessa"))
    if arq is None:
        continue
    try:
        h = hashlib.sha256(arq.read_bytes()).hexdigest()
    except OSError:
        continue
    grupos[h].append(reg.get("numero_remessa"))
protegidas = {r for v in grupos.values() if len(v) > 1 for r in v}

valor = Counter()
data = Counter()
liberariam = []
dependem_data = []
em_grupo = []

for reg in db.listar():
    if reg.get("status") != "INCOMPLETA":
        continue
    caminho = reg.get("caminho_comp_cliente")
    if not caminho:
        continue

    bruto = reg.get("campos_estado")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto)
        except Exception:
            continue
    if not isinstance(bruto, dict):
        continue

    # chave exata: o nome completo do arquivo, sem heuristica
    nome = Path(str(caminho)).name
    campos = bruto.get(nome)
    if campos is None:
        for k, v in bruto.items():
            if Path(str(k)).name == nome:
                campos = v
                break
    if not isinstance(campos, dict):
        valor["sem_chave"] += 1
        continue

    ev = str(campos.get("valor_reembolso") or "")
    ed = str(campos.get("data_reembolso") or "")
    valor[ev or "(ausente)"] += 1
    data[ed or "(ausente)"] += 1

    remessa = reg.get("numero_remessa")
    v = num(reg.get("valor_reembolso_cliente"))
    g = num(reg.get("valor_guia")) or num(reg.get("valor_pago_jadlog"))
    bate = v is not None and g is not None and abs(v - g) <= TOL
    dentro = remessa in protegidas
    if dentro:
        em_grupo.append(remessa)

    if ev.startswith("ok"):
        continue
    if bate and ed.startswith("ok"):
        liberariam.append((remessa, v, ev, dentro))
    elif bate:
        dependem_data.append((remessa, v, ed, dentro))

print("  valor_reembolso:")
for k, n in valor.most_common():
    print("    %3d  %s" % (n, k[:60]))
print()
print("  data_reembolso:")
for k, n in data.most_common():
    print("    %3d  %s" % (n, k[:60]))

print()
print("  INCOMPLETA dentro de comprovante compartilhado:", len(em_grupo))

print()
print("  liberariam so com a regra de valor:", len(liberariam))
for remessa, v, ev, dentro in liberariam:
    print("    %-18s %9.2f  %-16s protegida:%s"
          % (remessa, v, ev[:16], "sim" if dentro else "nao"))

print()
print("  dependem do patch de data:", len(dependem_data))
protegidas_data = [x for x in dependem_data if x[3]]
print("    dessas, dentro de grupo compartilhado:", len(protegidas_data))
for remessa, v, ed, dentro in protegidas_data[:15]:
    print("      %-18s %9.2f  %s" % (remessa, v, ed[:20]))
