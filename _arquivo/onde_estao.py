"""Onde estao os comprovantes. LE SOMENTE. Nao altera nada.

Compara a pasta de anexos com a linha de base do ponto de restauro de
20261204_154554 (945 pastas, 5450 arquivos) e mostra:

  1. quantos arquivos existem agora
  2. as pastas de remessa que ficaram vazias
  3. arquivos com nome temporario (~tmp_anexo_)
  4. arquivos de tamanho zero
  5. caminhos gravados no banco que nao existem mais no disco
  6. o que o ponto de restauro guardou

USO
    python onde_estao.py
    python onde_estao.py 18249200595902
"""
import sys
from pathlib import Path

import config
import database as db

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(getattr(config, "PASTA_ANEXOS_PADRAO"))
BASE_PASTAS = 945
BASE_ARQUIVOS = 5450
TMP = "~tmp_anexo_"
PONTO = Path("_backups") / "20261204_154554"
CHAVES = (
    ("caminho_guia", "guia"),
    ("caminho_comp_jadlog", "comp jadlog"),
    ("caminho_comp_cliente", "comp cliente"),
)


def contar(p):
    n = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                n += 1
        except OSError:
            pass
    return n


def secao(t):
    print()
    print("=" * 74)
    print(t)
    print("=" * 74)


def temp_do(caminho):
    """Arquivo com o mesmo nome, mas prefixado por ~tmp_anexo_."""
    p = Path(caminho)
    d = p.parent
    if not d.is_dir():
        return None
    for f in d.glob(TMP + "*"):
        try:
            if f.is_file() and f.name.endswith(p.name):
                return f
        except OSError:
            pass
    return None


def main():
    alvo = sys.argv[1] if len(sys.argv) > 1 else None

    secao("1. LINHA DE BASE")
    print("  pasta de anexos : %s" % ROOT)
    print("  existe          : %s" % ROOT.is_dir())
    if not ROOT.is_dir():
        print("  pasta nao encontrada. Confira PASTA_ANEXOS_PADRAO no config.")
        return

    pastas = [p for p in ROOT.iterdir() if p.is_dir()]
    agora = contar(ROOT)
    print("  pastas agora    : %d  (base %d)" % (len(pastas), BASE_PASTAS))
    print("  arquivos agora  : %d  (base %d)" % (agora, BASE_ARQUIVOS))
    print("  diferenca       : %+d arquivo(s)" % (agora - BASE_ARQUIVOS))

    secao("2. PASTAS VAZIAS E MAIORES")
    dados = []
    for p in pastas:
        dados.append((p.name, contar(p), len(list(p.glob("*")))))
    vazias = [d for d in dados if d[1] == 0]
    print("  pastas sem nenhum arquivo: %d" % len(vazias))
    for nome, _, _ in vazias[:20]:
        print("     %s" % nome)
    if len(vazias) > 20:
        print("     ... e %d outras" % (len(vazias) - 20))
    print()
    print("  12 pastas com mais arquivos:")
    for nome, total, diretos in sorted(dados, key=lambda x: -x[1])[:12]:
        print("     %-20s %3d arquivo(s)  (%d na raiz)" % (nome, total, diretos))

    secao("3. ARQUIVOS COM NOME TEMPORARIO")
    temps = []
    for f in ROOT.rglob(TMP + "*"):
        try:
            if f.is_file():
                temps.append(f)
        except OSError:
            pass
    print("  encontrados: %d" % len(temps))
    for f in temps[:25]:
        print("     %s" % f.relative_to(ROOT))
    if temps:
        print()
        print("  ATENCAO: o conteudo esta la, com o nome trocado.")
        print("  Estes podem ser renomeados de volta sem perda.")

    secao("4. ARQUIVOS DE TAMANHO ZERO")
    vazios = []
    for f in ROOT.rglob("*"):
        try:
            if f.is_file() and f.stat().st_size == 0:
                vazios.append(f)
        except OSError:
            pass
    print("  encontrados: %d" % len(vazios))
    for f in vazios[:25]:
        print("     %s" % f.relative_to(ROOT))
    if vazios:
        print()
        print("  ATENCAO: se este numero for alto, a deduplicacao por hash")
        print("  tratou todos como iguais e descartou os repetidos.")

    secao("5. CAMINHOS DO BANCO QUE NAO ESTAO NO DISCO")
    with db.cursor() as c:
        c.execute(
            "SELECT numero_remessa, caminho_guia, caminho_comp_jadlog, "
            "caminho_comp_cliente FROM reembolsos"
        )
        registros = [dict(x) for x in c.fetchall()]

    total_sumidos = 0
    recuperaveis = 0
    for chave, rotulo in CHAVES:
        preenchidos = [r for r in registros if (r.get(chave) or "").strip()]
        sumidos = [
            r for r in preenchidos if not Path(r[chave]).is_file()
        ]
        print("  %-14s %4d gravado(s), %4d sumido(s)"
              % (rotulo, len(preenchidos), len(sumidos)))
        total_sumidos += len(sumidos)
        for r in sumidos[:8]:
            t = temp_do(r[chave])
            marca = ""
            if t is not None:
                marca = "  <- existe como %s" % t.name
                recuperaveis += 1
            print("     %s  %s%s"
                  % (r["numero_remessa"], Path(r[chave]).name, marca))
        if len(sumidos) > 8:
            print("     ... e %d outros" % (len(sumidos) - 8))

    print()
    print("  total de caminhos sumidos: %d" % total_sumidos)
    print("  com arquivo temporario no lugar: %d" % recuperaveis)

    secao("6. PONTO DE RESTAURO")
    if not PONTO.is_dir():
        print("  %s nao encontrado" % PONTO)
    else:
        for p in sorted(PONTO.iterdir()):
            if p.is_dir():
                n = contar(p)
                if n > 100:
                    print("  %-24s %5d arquivo(s)" % (p.name, n))

    if alvo:
        secao("7. PASTA %s" % alvo)
        p = ROOT / alvo
        if not p.is_dir():
            print("  pasta nao encontrada em %s" % p)
        else:
            for f in sorted(p.iterdir()):
                try:
                    print("  %8d  %-58s  %s"
                          % (f.stat().st_size, f.name[:58],
                             f.stat().st_mtime_ns))
                except OSError:
                    print("  %8s  %s" % ("erro", f.name))


if __name__ == "__main__":
    main()
