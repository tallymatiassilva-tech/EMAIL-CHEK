from pathlib import Path
import ast

LOTE = r'''"""Processa um subconjunto das remessas de uma pasta.

O botao "Processar tudo" usa pipeline.processar_pasta_raiz(), que varre
todas as subpastas. Este script chama pipeline.processar_remessa() pasta
por pasta, apenas nas que voce escolher.

Exemplos:
    python lote.py --listar
    python lote.py --limite 20 --pular-conferidas
    python lote.py --intervalo 21 40
    python lote.py --remessas 18106900545290,18106900545291
    python lote.py --outlook "REEMBOLSO" --outlook-previa
    python lote.py --outlook "REEMBOLSO" --outlook-limite 20 --limite 20 --sim
"""
from __future__ import annotations

import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

import database as db
import pipeline
from config import PASTA_ANEXOS_PADRAO, Status

LARGURA = 78


def _linha(char="-"):
    print(char * LARGURA)


def _titulo(texto):
    print()
    _linha("=")
    print("  " + texto)
    _linha("=")


def _duracao(segundos):
    if segundos < 60:
        return "%.1fs" % segundos
    minutos, resto = divmod(int(segundos), 60)
    return "%dmin %02ds" % (minutos, resto)


def listar_subpastas(raiz):
    if not raiz.is_dir():
        raise SystemExit("Pasta nao encontrada: %s" % raiz)
    subpastas = sorted(p for p in raiz.iterdir() if p.is_dir())
    if not subpastas:
        raise SystemExit("Nenhuma subpasta de remessa em %s" % raiz)
    return subpastas


def ja_conferidas():
    try:
        return {r["numero_remessa"] for r in db.listar({"status": Status.CONFERIDO})}
    except Exception:
        try:
            return {
                r["numero_remessa"]
                for r in db.listar()
                if r.get("status") == Status.CONFERIDO
            }
        except Exception:
            return set()


def selecionar(subpastas, args):
    alvos = subpastas

    if args.recentes:
        alvos = sorted(alvos, key=lambda p: p.stat().st_mtime, reverse=True)

    if args.remessas:
        pedidas = [x.strip() for x in args.remessas.split(",") if x.strip()]
        por_nome = {p.name: p for p in alvos}
        faltando = [x for x in pedidas if x not in por_nome]
        if faltando:
            print("  AVISO: %d nao encontrada(s): %s" % (len(faltando), ", ".join(faltando)))
        alvos = [por_nome[x] for x in pedidas if x in por_nome]

    if args.intervalo:
        inicio, fim = args.intervalo
        if inicio < 1 or fim < inicio:
            raise SystemExit("Intervalo invalido. Use --intervalo 1 20")
        alvos = alvos[inicio - 1:fim]

    if args.limite:
        alvos = alvos[:args.limite]

    if args.pular_conferidas:
        prontas = ja_conferidas()
        antes = len(alvos)
        alvos = [p for p in alvos if p.name not in prontas]
        print("  %d remessa(s) ja CONFERIDO ignorada(s)" % (antes - len(alvos)))

    return alvos


def mostrar_previa(alvos, raiz):
    _titulo("%d REMESSA(S) SELECIONADA(S)" % len(alvos))
    print("  Pasta: %s" % raiz)
    for i, pasta in enumerate(alvos[:30], 1):
        qtd = len(list(pasta.glob("*.pdf")))
        print("   %3d. %-22s %d PDF(s)" % (i, pasta.name, qtd))
    if len(alvos) > 30:
        print("   ... e mais %d" % (len(alvos) - 30))
    _linha()


def processar(alvos, args):
    _titulo("PROCESSANDO %d REMESSA(S)" % len(alvos))
    print("  Inicio: %s" % datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    _linha()

    inicio = time.time()
    linhas = []

    for i, pasta in enumerate(alvos, 1):
        remessa = pasta.name
        total = len(alvos)

        if not list(pasta.glob("*.pdf")):
            print("  [%3d/%3d] %-22s SEM PDF - pulada" % (i, total, remessa))
            linhas.append({
                "remessa": remessa, "resultado": "SEM PDF", "status": "",
                "completa": "", "motivo": "pasta sem PDF", "segundos": 0,
            })
            continue

        t0 = time.time()
        try:
            res = pipeline.processar_remessa(pasta, remessa)
        except KeyboardInterrupt:
            print("\n  Interrompido em %s." % remessa)
            break
        except Exception as e:
            res = {"ok": False, "motivo": "%s: %s" % (type(e).__name__, e)}

        dur = time.time() - t0
        ok = bool(res.get("ok"))
        status = res.get("status") or "-"
        completa = res.get("completa")
        motivo = (res.get("motivo") or "").strip()[:55]

        if ok:
            marca = "OK " if completa else "INC"
            print("  [%3d/%3d] %-22s %s %-20s %5.1fs %s"
                  % (i, total, remessa, marca, status, dur, motivo))
        else:
            print("  [%3d/%3d] %-22s ERRO %s" % (i, total, remessa, motivo))

        linhas.append({
            "remessa": remessa,
            "resultado": "OK" if ok else "ERRO",
            "status": status,
            "completa": "" if completa is None else ("sim" if completa else "nao"),
            "motivo": motivo,
            "segundos": round(dur, 1),
        })

        if not ok and args.parar_no_erro:
            print("  Parando no primeiro erro (--parar-no-erro).")
            break

    _linha()
    print("  Tempo total: %s" % _duracao(time.time() - inicio))

    if not linhas:
        print("  Nada foi processado.")
        return linhas

    ok = sum(1 for l in linhas if l["resultado"] == "OK")
    erros = sum(1 for l in linhas if l["resultado"] == "ERRO")
    sem_pdf = sum(1 for l in linhas if l["resultado"] == "SEM PDF")
    incompletas = sum(1 for l in linhas if l["completa"] == "nao")
    conferidas = sum(1 for l in linhas if l["status"] == Status.CONFERIDO)

    print("  Processadas: %d | Incompletas: %d | Erros: %d | Sem PDF: %d"
          % (ok, incompletas, erros, sem_pdf))
    print("  Em CONFERIDO: %d de %d" % (conferidas, len(linhas)))
    return linhas


def gravar_csv(linhas, caminho):
    if not linhas:
        print("  Nada para gravar no CSV.")
        return
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=list(linhas[0].keys()), delimiter=";")
        escritor.writeheader()
        escritor.writerows(linhas)
    print("  Relatorio: %s" % caminho)


def main():
    parser = argparse.ArgumentParser(
        description="Processa apenas parte das remessas de uma pasta."
    )
    parser.add_argument("--pasta", default=str(PASTA_ANEXOS_PADRAO),
                        help="Pasta raiz (padrao: %s)" % PASTA_ANEXOS_PADRAO)
    parser.add_argument("--limite", type=int, help="Processa apenas as N primeiras")
    parser.add_argument("--intervalo", type=int, nargs=2, metavar=("INI", "FIM"),
                        help="Processa da posicao INI a FIM")
    parser.add_argument("--remessas", help="Lista de numeros separados por virgula")
    parser.add_argument("--pular-conferidas", action="store_true",
                        help="Ignora remessas que ja estao em CONFERIDO")
    parser.add_argument("--recentes", action="store_true",
                        help="Ordena das pastas mais recentes para as mais antigas")
    parser.add_argument("--parar-no-erro", action="store_true",
                        help="Interrompe no primeiro erro")
    parser.add_argument("--csv", help="Grava o resultado num arquivo CSV")
    parser.add_argument("--listar", action="store_true",
                        help="So mostra as remessas, sem processar")
    parser.add_argument("--sim", action="store_true",
                        help="Nao pede confirmacao")
    parser.add_argument("--outlook", metavar="PASTA",
                        help="Baixa os anexos dessa pasta do Outlook antes de processar")
    parser.add_argument("--outlook-previa", action="store_true",
                        help="Com --outlook, apenas conta os e-mails")
    parser.add_argument("--outlook-limite", type=int,
                        help="Com --outlook, baixa no maximo N e-mails")
    args = parser.parse_args()

    if args.outlook:
        try:
            import coletar
        except ImportError:
            raise SystemExit("coletar.py nao encontrado nesta pasta.")
        print()
        res = coletar.coletar(pasta_nome=args.outlook,
                              limite=args.outlook_limite,
                              previa=args.outlook_previa)
        if not res.get("ok"):
            raise SystemExit("Coleta falhou: %s" % res.get("motivo"))
        print()
        print("  Coleta: %d e-mail(s) | %d remessa(s) | %d anexo(s) | "
              "%d ja existiam | %d sem remessa | %d erro(s)"
              % (res["emails"], res["remessas"], res["anexos"],
                 res["pulados"], res["ignorados"], res["erros"]))
        if args.outlook_previa:
            print("  Previa: nada foi baixado.")
            return

    raiz = Path(args.pasta)
    subpastas = listar_subpastas(raiz)
    alvos = selecionar(subpastas, args)

    if not alvos:
        raise SystemExit("Nenhuma remessa sobrou depois dos filtros.")

    mostrar_previa(alvos, raiz)

    if args.listar:
        print("  Modo --listar: nada foi processado.")
        return

    if not args.sim:
        resposta = input("  Confirma o processamento? (s/N): ").strip().lower()
        if resposta not in ("s", "sim", "y", "yes"):
            print("  Cancelado. Nada foi processado.")
            return

    linhas = processar(alvos, args)

    if args.csv:
        gravar_csv(linhas, args.csv)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n  Interrompido pelo usuario.")
'''

# ------------------------------------------------------- 1. lote.py
alvo = Path("lote.py")
if alvo.exists():
    print("AVISO: lote.py ja existe - nao sobrescrevi.")
else:
    ast.parse(LOTE)
    alvo.write_text(LOTE, encoding="utf-8")
    print("criado: lote.py")

# ------------------------------------------------------- 2. coletar.py
c = Path("coletar.py")
if not c.is_file():
    print("AVISO: coletar.py nao encontrado - pule esta etapa.")
else:
    raw = c.read_bytes()
    crlf = b"\r\n" in raw
    src = raw.decode("utf-8").replace("\r\n", "\n")
    mudou = []

    # a) escape invalido no docstring
    antes = src
    src = src.replace("PASTA_ANEXOS_PADRAO\\<remessa>\\",
                      "PASTA_ANEXOS_PADRAO/<remessa>/")
    if src != antes:
        mudou.append("escape do docstring")

    # b) colisao de nome de anexo no mesmo run
    ANTES_ALVO = '''                alvo = raiz / remessa / nome_arq
                if alvo.exists():
                    pulados += 1
                    continue
                if previa:
                    anexos += 1
                    continue
'''
    DEPOIS_ALVO = '''                alvo = raiz / remessa / nome_arq
                chave = (remessa, nome_arq.lower())
                if alvo.exists() and chave in vistos:
                    # Segundo anexo com o mesmo nome no mesmo run. Pular
                    # faria um documento da remessa desaparecer; grava
                    # com sufixo _2, _3.
                    base, ext = alvo.stem, alvo.suffix
                    n = 2
                    while (alvo.parent / (base + "_%d" % n + ext)).exists():
                        n += 1
                    alvo = alvo.parent / (base + "_%d" % n + ext)
                elif alvo.exists():
                    pulados += 1
                    vistos.add(chave)
                    continue
                vistos.add(chave)
                if previa:
                    anexos += 1
                    continue
'''
    if ANTES_ALVO in src:
        src = src.replace(ANTES_ALVO, DEPOIS_ALVO)
        mudou.append("colisao de nome")

    # c) declara o conjunto vistos
    ANTES_VISTOS = "    remessas = set()\n    erros = 0\n"
    DEPOIS_VISTOS = "    remessas = set()\n    vistos = set()\n    erros = 0\n"
    if "vistos = set()" not in src and ANTES_VISTOS in src:
        src = src.replace(ANTES_VISTOS, DEPOIS_VISTOS)
        mudou.append("conjunto vistos")

    if not mudou:
        print("coletar.py: nenhuma ancora encontrada - nada alterado.")
    else:
        ast.parse(src)
        Path("coletar_antes_patch.py.bak").write_bytes(raw)
        c.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
        print("coletar.py: " + ", ".join(mudou) + " (backup: coletar_antes_patch.py.bak)")
