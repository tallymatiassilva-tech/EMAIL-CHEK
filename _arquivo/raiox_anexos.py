"""Raio-X da duplicacao de anexos e das imagens de assinatura.

1. Duplicatas reais por hash de conteudo nas pastas de remessa.
2. Onde o app grava anexo do Outlook e como monta o nome do arquivo.
3. Existe registro de e-mail ja importado (idempotencia)?
4. Perfil dos arquivos: quanto e logo/assinatura e nao documento.

Somente leitura. Nao apaga, nao move, nao renomeia nada.
"""
import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

IGNORAR = ("patch_", "ver_", "ler_", "auditar", "classificar_", "diagnos",
           "preencher_", "raiox_", "conferir_", "analisar_", "preparar_",
           "teste_")

FALA_OUTLOOK = re.compile(
    r"outlook|imaplib|win32com|extract_msg|msg_parser|graph\.microsoft|"
    r"\.eml\b|\.msg\b|attachment", re.I)

FAZ_GRAVACAO = re.compile(
    r"\.save\(|shutil\.copy|write_bytes|open\([^)]*(?:wb|ab)|"
    r"nome_arquivo|filename|stem|suffix|contador|existe|exists\(|"
    r"sha256|md5|hash|dedup", re.I)

IMG = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
NOME_SUSPEITO = re.compile(
    r"(image\d*|img\d*|logo|assinatura|signature|cartao|vcard|icone|icon)", re.I)


def hash_de(arq):
    try:
        if arq.stat().st_size > 8 * 1024 * 1024:
            return None
        return hashlib.sha256(arq.read_bytes()).hexdigest()
    except OSError:
        return None


print("=" * 78)
print("1. DUPLICATAS REAIS NAS PASTAS (por hash de conteudo)")
print("=" * 78)

grupos = defaultdict(list)
total_arquivos = total_bytes = 0
por_ext = Counter()
pequenos_suspeitos = 0
pastas_com_duplicata = 0

pastas = [p for p in sorted(Path(PASTA_ANEXOS_PADRAO).iterdir()) if p.is_dir()]
print("  pastas de remessa:", len(pastas))

for pasta in pastas:
    interno = defaultdict(list)
    for f in pasta.iterdir():
        if not f.is_file():
            continue
        h = hash_de(f)
        if h is None:
            continue
        interno[h].append(f)
        grupos[h].append(f)
        total_arquivos += 1
        por_ext[f.suffix.lower()] += 1
        total_bytes += f.stat().st_size
        if f.suffix.lower() in IMG and f.stat().st_size < 30 * 1024 \
                and NOME_SUSPEITO.search(f.name):
            pequenos_suspeitos += 1
    if any(len(v) > 1 for v in interno.values()):
        pastas_com_duplicata += 1

repetidos = {h: fs for h, fs in grupos.items() if len(fs) > 1}
copias_extras = sum(len(fs) - 1 for fs in repetidos.values())
desperdicio = sum(fs[0].stat().st_size * (len(fs) - 1) for fs in repetidos.values())

print("  arquivos analisados :", total_arquivos)
print("  bytes totais        : %.1f MB" % (total_bytes / 1024 / 1024))
print("  conteudos repetidos :", len(repetidos))
print("  copias extras       :", copias_extras)
print("  espaco desperdicado : %.1f MB" % (desperdicio / 1024 / 1024))
print("  pastas com duplicata:", pastas_com_duplicata, "de", len(pastas))
print()
print("  por extensao:", dict(por_ext.most_common(8)))
print("  imagens pequenas com nome de logo/assinatura:", pequenos_suspeitos)

print()
print("  10 casos com mais copias:")
for h, fs in sorted(repetidos.items(), key=lambda kv: -len(kv[1]))[:10]:
    kb = fs[0].stat().st_size / 1024
    quantas_pastas = len({f.parent.name for f in fs})
    print("    %2d copias | %7.1f KB | %-30s | %d pasta(s)"
          % (len(fs), kb, fs[0].name[:30], quantas_pastas))
    for f in fs[:6]:
        print("        %s/%s" % (f.parent.name, f.name))

print()
print("=" * 78)
print("2. CODIGO QUE GRAVA ANEXO E MONTA O NOME")
print("=" * 78)
achou = False
for arq in sorted(Path(".").glob("*.py")):
    if arq.name.startswith(IGNORAR):
        continue
    try:
        texto = arq.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError:
        continue
    if not FALA_OUTLOOK.search(texto):
        continue
    linhas = texto.splitlines()
    hits = [(i, l.strip()) for i, l in enumerate(linhas, 1)
            if FAZ_GRAVACAO.search(l) and not l.strip().startswith("#")]
    if not hits:
        continue
    achou = True
    print()
    print("  %s  (%d linha(s))" % (arq.name, len(linhas)))
    for i, l in hits[:18]:
        print("    L%-5d %s" % (i, l[:84]))
    if len(hits) > 18:
        print("    ... e mais", len(hits) - 18)

if not achou:
    print("  nenhum modulo com leitura de Outlook e gravacao de anexo")

print()
print("=" * 78)
print("3. REGISTRO DE E-MAIL JA IMPORTADO")
print("=" * 78)
with db.cursor() as cur:
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tabelas = [r["name"] for r in cur.fetchall()]
print("  tabelas:", tabelas)
sugestivas = [t for t in tabelas
              if re.search(r"email|import|anexo|mensagem|processad", t, re.I)]
print("  tabelas com cara de registro:", sugestivas or "nenhuma")
for ext in (".json", ".csv", ".txt"):
    for f in sorted(Path(".").glob("*" + ext)):
        if re.search(r"import|process|visto|registry|indice|histor", f.name, re.I):
            print("  arquivo de indice:", f.name,
                  "%.1f KB" % (f.stat().st_size / 1024))

print()
print("=" * 78)
print("4. RESUMO")
print("=" * 78)
if repetidos:
    print("  DUPLICACAO CONFIRMADA: %d conteudos repetidos, %d copias extras, %.1f MB"
          % (len(repetidos), copias_extras, desperdicio / 1024 / 1024))
else:
    print("  nenhuma duplicata por conteudo encontrada")
print("  SUJEIRA PROVAVEL: %d imagens pequenas de logo/assinatura" % pequenos_suspeitos)
