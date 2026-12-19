"""Confere se o caminho de comprovante gravado no banco existe no disco.

Diferenca do verificar_reparo.py: aqui o teste e o caminho literal da
coluna caminho_comp_cliente, nao o padrao comprovante_cliente_* na pasta.
Isso separa "ponteiro quebrado" de "arquivo com outro nome".

Uso:
    python conferir_caminhos.py
    python conferir_caminhos.py --lista
"""
import argparse
from pathlib import Path

import database as db
from config import PASTA_ANEXOS_PADRAO

EXT = (".jpg", ".jpeg", ".png", ".pdf", ".tif", ".tiff", ".bmp")


def arquivos_da_pasta(pasta, limite=6):
    try:
        itens = [
            f for f in pasta.iterdir()
            if f.is_file() and f.suffix.lower() in EXT
        ]
    except OSError:
        return []
    itens.sort(
        key=lambda f: (0 if "comprovante" in f.name.lower() else 1, f.name)
    )
    return itens[:limite]


def resolver(caminho, pasta):
    """Testa o caminho gravado em tres formas plausíveis."""
    p = Path(caminho)
    candidatos = [p]
    if not p.is_absolute():
        candidatos.append(Path.cwd() / p)
    candidatos.append(pasta / p.name)
    for c in candidatos:
        if c.is_file():
            return c
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lista", action="store_true")
    a = ap.parse_args()

    raiz = Path(PASTA_ANEXOS_PADRAO)
    total = ok = 0
    quebrados = []
    sem_valor = []

    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        reg = db.buscar_por_remessa(pasta.name)
        if not reg:
            continue
        caminho = reg.get("caminho_comp_cliente")
        if not caminho:
            continue

        total += 1
        achado = resolver(caminho, pasta)
        if achado:
            ok += 1
        else:
            quebrados.append((pasta.name, str(caminho), reg))

        if reg.get("valor_reembolso_cliente") is None:
            sem_valor.append(pasta.name)

    print("=" * 74)
    print("CAMINHOS GRAVADOS NA COLUNA caminho_comp_cliente")
    print("=" * 74)
    print("  total                       :", total)
    print("  existem no disco            :", ok)
    print("  NAO existem                 :", len(quebrados))
    print()
    print("  remessas com valor vazio    :", len(sem_valor))

    if quebrados:
        print()
        print("=" * 74)
        print("PONTEIROS QUEBRADOS")
        print("=" * 74)
        for remessa, caminho, reg in quebrados:
            pasta = raiz / remessa
            print()
            print("  %s  [%s]" % (remessa, reg.get("status")))
            print("    gravado :", caminho[:66])
            print("    valor   :", reg.get("valor_reembolso_cliente"))
            if a.lista:
                arquivos = arquivos_da_pasta(pasta)
                if arquivos:
                    print("    na pasta:")
                    for f in arquivos:
                        print("       ", f.name[:56], f.stat().st_size, "B")
                else:
                    print("    na pasta: nenhum pdf ou imagem")

    if sem_valor:
        print()
        print("=" * 74)
        print("SEM VALOR DE REEMBOLSO (%d)" % len(sem_valor))
        print("=" * 74)
        for n in sem_valor:
            reg = db.buscar_por_remessa(n) or {}
            existe = resolver(reg.get("caminho_comp_cliente") or "", raiz / n)
            print("  %-18s %-20s arquivo: %s"
                  % (n, reg.get("status"),
                     "sim" if existe else "NAO"))


if __name__ == "__main__":
    main()
