"""Mede o efeito real do cache de layout na classificacao.

1. Confirma se buscar_layout tem chamador (o cache guarda padrao de
   rotulo que ninguem aplica).
2. Reclassifica os documentos das INCOMPLETA com e sem o cache de tipo,
   para ver quantos mudam de tipo.
3. Mostra a distribuicao de confirmacoes/taxa_acerto.

Somente leitura. O cache de tipo e desligado em memoria e restaurado.
"""
from pathlib import Path

import config
import database as db
import document_classifier
import layout_cache
from config import PASTA_ANEXOS_PADRAO

print("=" * 76)
print("1. QUEM CHAMA buscar_layout")
print("=" * 76)
achou = False
for arq in sorted(Path.cwd().glob("*.py")):
    if arq.name in ("verificar_layout.py", "medir_cache.py"):
        continue
    try:
        linhas = arq.read_text(
            encoding="utf-8-sig", errors="ignore"
        ).splitlines()
    except OSError:
        continue
    for i, l in enumerate(linhas, 1):
        b = l.strip()
        if b.startswith("#") or b.startswith("def "):
            continue
        if "buscar_layout" in b:
            print("  %-24s L%-5d %s" % (arq.name, i, b[:70]))
            achou = True
if not achou:
    print("  nenhum chamador: buscar_layout e codigo morto")

print()
print("=" * 76)
print("2. LAYOUTS APRENDIDOS")
print("=" * 76)
for lay in layout_cache.listar_layouts() or []:
    print("  %-34s acerto %5.1f  confirmacoes %5s  ultimo %s"
          % (str(lay.get("nome_layout"))[:34],
             float(lay.get("taxa_acerto") or 0),
             lay.get("confirmacoes"),
             str(lay.get("ultima_utilizacao") or "")[:16]))

print()
print("=" * 76)
print("3. CLASSIFICACAO COM E SEM CACHE")
print("=" * 76)


def resolver(caminho, remessa):
    p = Path(str(caminho))
    for c in (p, Path.cwd() / p,
              Path(PASTA_ANEXOS_PADRAO) / str(remessa) / p.name):
        if c.is_file():
            return c
    return None


incompletas = [r for r in db.listar() if r.get("status") == "INCOMPLETA"]
mudam = []
erros = 0
total = 0

original = layout_cache.buscar_tipo_por_hash
try:
    for reg in incompletas:
        remessa = reg.get("numero_remessa")
        for campo in ("caminho_guia", "caminho_comp_jadlog",
                      "caminho_comp_cliente"):
            arq = resolver(reg.get(campo) or "", remessa)
            if arq is None:
                continue
            total += 1
            try:
                layout_cache.buscar_tipo_por_hash = original
                com_cache, _ = document_classifier.classificar(arq)
                layout_cache.buscar_tipo_por_hash = lambda texto: None
                sem_cache, _ = document_classifier.classificar(arq)
            except Exception:
                erros += 1
                continue
            finally:
                layout_cache.buscar_tipo_por_hash = original
            if com_cache != sem_cache:
                mudam.append((remessa, arq.name, sem_cache, com_cache))
finally:
    layout_cache.buscar_tipo_por_hash = original

print("  documentos avaliados:", total, "| erro:", erros)
print("  mudam de tipo por causa do cache:", len(mudam))
for remessa, nome, sem, com in mudam[:20]:
    print("    %-18s %-34s %s -> %s"
          % (remessa, nome[:34], sem, com))
if len(mudam) > 20:
    print("    ... e mais", len(mudam) - 20)
