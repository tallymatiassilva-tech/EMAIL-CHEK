"""Vincula em lote o comprovante do cliente as remessas pendentes.

Uma unica sessao do Outlook para todas as remessas: em vez de varrer as
pastas uma vez por remessa, faz uma passada so, monta um indice de
numero -> e-mails e depois consulta o indice.

Uso:
    python vincular_lote.py --dry-run
    python vincular_lote.py --limite 5
    python vincular_lote.py
    python vincular_lote.py --reprocessar

Opcoes:
    --dry-run       so mostra o que seria feito, nao copia nada
    --limite N      processa no maximo N remessas
    --dias N        considera e-mails dos ultimos N dias (padrao 730)
    --reprocessar   roda o pipeline na remessa depois de vincular
    --refazer       ignora o progresso salvo e recomeca do zero

Progresso fica em _vinculo_lote.json e o relatorio em _vinculo_lote.csv,
entao uma execucao interrompida continua de onde parou. Rode o mesmo
comando de novo para retomar.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import database as db
import outlook_reader as ol
from config import PASTA_ANEXOS_PADRAO, Status, TipoDoc
from document_classifier import classificar

EXT_OK = {
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp",
    ".xlsx", ".xls", ".csv",
}
MIN_BYTES = 15000
MAX_ANEXOS_EMAIL = 25
NIVEL_MAX = 8
RE_NUMERO = re.compile(r"(?<![0-9])(\d{14})(?![0-9])")
SEM_COMPROVANTE = (Status.AGUARDANDO, Status.INCOMPLETA)

ARQ_PROGRESSO = Path("_vinculo_lote.json")
ARQ_RELATORIO = Path("_vinculo_lote.csv")
FALHAS_SALVAR = []
PASTA_TEMP = Path("_vinculo_temp_lote").resolve()  # absoluto: SaveAsFile


# ---------------------------------------------------------------------------
# PREFLIGHT
# ---------------------------------------------------------------------------
def preflight():
    """Checagens rapidas antes de comecar."""
    ok = True
    if not Path("pdf_reader.py").is_file():
        print("  ATENCAO: pdf_reader.py nao esta nesta pasta.")
        ok = False
    else:
        fonte = Path("pdf_reader.py").read_text(encoding="utf-8-sig", errors="ignore")
        if "_data_extenso" not in fonte:
            print("  AVISO: pdf_reader.py ainda nao tem a leitura de data por")
            print("         extenso. O vinculo vai funcionar, mas a remessa")
            print("         continuara INCOMPLETA por data_reembolso.")
    return ok


# ---------------------------------------------------------------------------
# REMESSAS PENDENTES
# ---------------------------------------------------------------------------
def remessas_pendentes():
    """Remessas no banco que esperam o comprovante do cliente."""
    raiz = Path(PASTA_ANEXOS_PADRAO)
    if not raiz.is_dir():
        return []
    alvos = []
    for pasta in sorted(raiz.iterdir()):
        if not pasta.is_dir():
            continue
        registro = db.buscar_por_remessa(pasta.name)
        if not registro:
            continue
        if registro.get("caminho_comp_cliente"):
            continue
        if registro.get("status") not in SEM_COMPROVANTE:
            continue
        alvos.append(pasta.name)
    return alvos


# ---------------------------------------------------------------------------
# INDICE: UMA PASSADA PELO OUTLOOK
# ---------------------------------------------------------------------------
def indexar(ns, alvos, dias):
    """Uma varredura completa. Devolve numero -> lista de (pasta, assunto, item)."""
    indice = {}
    contadores = {"lidos": 0, "uteis": 0}

    def andar(pasta, prefixo, nivel=0):
        if nivel > NIVEL_MAX:
            return
        caminho = prefixo + "/" + pasta.Name if prefixo else pasta.Name

        try:
            itens = pasta.Items
        except Exception:
            itens = None

        if itens is not None and dias:
            corte = (datetime.now() - timedelta(days=dias)).strftime(
                "%d/%m/%Y %H:%M %p"
            )
            try:
                itens = itens.Restrict("[ReceivedTime] >= '" + corte + "'")
            except Exception:
                pass

        if itens is not None:
            try:
                for item in itens:
                    try:
                        if getattr(item, "Class", None) != ol.CLASSE_EMAIL:
                            continue
                        assunto = item.Subject or ""
                    except Exception:
                        continue

                    contadores["lidos"] += 1
                    if contadores["lidos"] % 500 == 0:
                        print(
                            "    ... %d e-mails lidos, %d uteis"
                            % (contadores["lidos"], contadores["uteis"])
                        )

                    for m in RE_NUMERO.finditer(assunto):
                        numero = m.group(1)
                        if numero not in alvos:
                            continue
                        indice.setdefault(numero, []).append(
                            (caminho, assunto, item)
                        )
                        contadores["uteis"] += 1
            except Exception as e:
                print("    aviso em", caminho[-40:], "-", e)

        try:
            filhas = list(pasta.Folders)
        except Exception:
            filhas = []
        for sub in filhas:
            try:
                andar(sub, caminho, nivel + 1)
            except Exception:
                continue

    for loja in ns.Folders:
        try:
            andar(loja, "")
        except Exception as e:
            print("  aviso na loja", getattr(loja, "Name", "?"), "-", e)

    return indice, contadores


# ---------------------------------------------------------------------------
# ANEXOS E CLASSIFICACAO
# ---------------------------------------------------------------------------
def anexos_candidatos(item, temp):
    """Salva os anexos que podem ser documento na pasta temporaria."""
    salvos = []
    try:
        anexos = item.Attachments
        total = int(anexos.Count)
    except Exception:
        return salvos

    for i in range(1, min(total, MAX_ANEXOS_EMAIL) + 1):
        try:
            a = anexos.Item(i)
            nome = str(a.FileName or "") or "anexo_%02d" % i
            try:
                tam = int(a.Size)
            except Exception:
                tam = 0
        except Exception:
            continue

        if Path(nome).suffix.lower() not in EXT_OK:
            continue
        if tam and tam < MIN_BYTES:
            continue
        if nome.lower().startswith("~wrd"):
            continue

        alvo = temp / ("%02d_%s" % (i, nome))
        if alvo.exists():
            alvo = temp / ("%02d_%s" % (i, nome.replace(".", "_.")))
        try:
            a.SaveAsFile(str(alvo))
        except Exception as e:
            print("      falha ao salvar %s: %s" % (nome, e))
            FALHAS_SALVAR.append("%s: %s" % (nome, str(e)[:80]))
            continue
        salvos.append(alvo)

    return salvos


def _hash(caminho):
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _nome_livre(caminho):
    if not caminho.exists():
        return caminho
    n = 1
    while True:
        tentativa = caminho.parent / (
            "%s_%d%s" % (caminho.stem, n, caminho.suffix)
        )
        if not tentativa.exists():
            return tentativa
        n += 1


def procurar_comprovante(numero, itens, temp):
    """Devolve (arquivo, pasta_origem) do comprovante do cliente."""
    for pasta, assunto, item in itens:
        for f in anexos_candidatos(item, temp):
            try:
                tipo, conf = classificar(f)
            except Exception as e:
                print("        ? %s (%s)" % (f.name[:38], e))
                continue
            if tipo == TipoDoc.COMP_CLIENTE:
                print(
                    "        OK %-38s %s (%.0f%%) em %s"
                    % (f.name[:38], tipo, conf, pasta[-30:])
                )
                return f, pasta, assunto
    return None, None, None


# ---------------------------------------------------------------------------
# VINCULO DE UMA REMESSA
# ---------------------------------------------------------------------------
def vincular(numero, itens, destino_raiz, dry_run, reprocessar):
    temp = PASTA_TEMP / numero
    if temp.exists():
        shutil.rmtree(temp)
    temp.mkdir(parents=True, exist_ok=True)

    try:
        achado, origem, assunto = procurar_comprovante(numero, itens, temp)
    finally:
        pass

    if not achado:
        shutil.rmtree(temp, ignore_errors=True)
        return "sem_comprovante", "", origem or ""

    if dry_run:
        print("      [dry-run] copiaria", achado.name)
        shutil.rmtree(temp, ignore_errors=True)
        return "dry_run", achado.name, origem

    destino = (Path(destino_raiz) / numero).resolve()
    destino.mkdir(parents=True, exist_ok=True)

    nome_base = achado.name.split("_", 1)[-1]
    alvo = _nome_livre(destino / ("comprovante_cliente_" + nome_base))

    if alvo.exists() and _hash(alvo) == _hash(achado):
        print("      identico ja estava na pasta:", alvo.name)
    else:
        shutil.copy2(achado, alvo)
        print("      copiado para", alvo.name)

    shutil.rmtree(temp, ignore_errors=True)

    if reprocessar:
        import pipeline
        try:
            res = pipeline.processar_remessa(destino, numero)
            print("      pipeline:", res.get("ok"), "|", res.get("motivo", "ok"))
        except Exception as e:
            print("      reprocessamento falhou:", e)
            return "vinculado_erro_pipeline", alvo.name, origem

    return "vinculado", alvo.name, origem


# ---------------------------------------------------------------------------
# PROGRESSO
# ---------------------------------------------------------------------------
def carregar_progresso():
    if not ARQ_PROGRESSO.is_file():
        return {}
    try:
        return json.loads(ARQ_PROGRESSO.read_text(encoding="utf-8"))
    except Exception:
        return {}


def salvar_progresso(progresso):
    ARQ_PROGRESSO.write_text(
        json.dumps(progresso, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def registrar_csv(linha):
    novo = not ARQ_RELATORIO.exists()
    with ARQ_RELATORIO.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        if novo:
            w.writerow(["remessa", "resultado", "arquivo", "origem", "quando"])
        w.writerow(linha)


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(
        description="Vincula comprovantes do cliente em lote."
    )
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limite", type=int, default=0)
    p.add_argument("--dias", type=int, default=730)
    p.add_argument("--reprocessar", action="store_true")
    p.add_argument("--refazer", action="store_true")
    args = p.parse_args()

    print("=== preflight ===")
    preflight()

    print()
    print("=== remessas pendentes ===")
    pendentes = remessas_pendentes()
    print("  no banco, sem comprovante do cliente:", len(pendentes))

    progresso = {} if args.refazer else carregar_progresso()
    feitas = set(progresso.keys())

    fila = [n for n in pendentes if n not in feitas]
    if args.limite:
        fila = fila[: args.limite]

    print("  ja processadas antes:", len(feitas))
    print("  nesta execucao      :", len(fila))

    if not fila:
        print()
        print("nada a fazer. Use --refazer para reprocessar tudo.")
        return

    print()
    print("=== indexando o Outlook (uma passada) ===")
    inicio = time.time()
    ns = ol._conectar()
    indice, contadores = indexar(ns, set(fila), args.dias)
    print(
        "  %d e-mails lidos | %d uteis | %d remessas com e-mail | %.0fs"
        % (
            contadores["lidos"],
            contadores["uteis"],
            len(indice),
            time.time() - inicio,
        )
    )

    print()
    print("=== vinculando ===")
    resumo = {}
    for n, numero in enumerate(fila, 1):
        print()
        print("[%d/%d] %s" % (n, len(fila), numero))
        itens = indice.get(numero)
        if not itens:
            print("      nenhum e-mail com o numero no assunto")
            resultado, arquivo, origem = "sem_email", "", ""
        else:
            print("      e-mails:", len(itens))
            try:
                resultado, arquivo, origem = vincular(
                    numero, itens, PASTA_ANEXOS_PADRAO,
                    args.dry_run, args.reprocessar,
                )
            except Exception as e:
                print("      ERRO:", e)
                resultado, arquivo, origem = "erro", "", str(e)[:120]

        resumo[resultado] = resumo.get(resultado, 0) + 1
        progresso[numero] = {
            "resultado": resultado,
            "arquivo": arquivo,
            "origem": origem,
            "quando": datetime.now().isoformat(timespec="seconds"),
        }
        if not args.dry_run:
            salvar_progresso(progresso)
        registrar_csv(
            [
                numero, resultado, arquivo, origem,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ]
        )

    print()
    print("=== resumo ===")
    for chave in sorted(resumo):
        print("  %-24s %d" % (chave + ":", resumo[chave]))
    print()
    if FALHAS_SALVAR:
        print()
        print("  ATENCAO: %d anexo(s) nao puderam ser salvos" % len(FALHAS_SALVAR))
        for f in FALHAS_SALVAR[:5]:
            print("     ", f)
        print("  anexo nao salvo nao e classificado: o resumo acima subestima.")
    print("  relatorio :", ARQ_RELATORIO.name)
    print("  progresso :", ARQ_PROGRESSO.name)
    print("  tempo     : %.0fs" % (time.time() - inicio))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
        print("interrompido. o progresso salvo permite continuar depois.")
        sys.exit(1)
