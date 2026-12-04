from pathlib import Path
import ast

COLETAR = r'''"""Coleta de anexos do Outlook por terminal, sem Streamlit.

Le os e-mails de uma pasta do Outlook, identifica o numero da remessa no
assunto e grava os anexos em PASTA_ANEXOS_PADRAO\<remessa>\.

Roda em processo comum, entao nao sofre com o erro 0x800401FD
("objeto nao conectado ao servidor"), que aparece quando o objeto COM e
usado numa thread diferente da que o criou - o que acontece a cada rerun
do Streamlit.

Exemplos:
    python coletar.py --pastas
    python coletar.py --pasta "Reembolsos" --previa
    python coletar.py --pasta "Reembolsos"
    python coletar.py --pasta "Reembolsos" --limite 20
"""
from __future__ import annotations

import argparse
import re
import unicodedata
from pathlib import Path

try:
    from config import PASTA_ANEXOS_PADRAO
except Exception:
    PASTA_ANEXOS_PADRAO = Path("data") / "Reembolsos"

EXTENSOES = (".pdf",)
CLASSE_EMAIL = 43


def abrir_outlook():
    """Devolve o namespace MAPI de uma conexao nova."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    app = win32com.client.Dispatch("Outlook.Application")
    return app.GetNamespace("MAPI")


def _normalizar(texto):
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return t.strip().lower()


def _andar(pasta, prefixo, acumulado):
    nome = (prefixo + "/" if prefixo else "") + pasta.Name
    acumulado.append((nome, pasta))
    try:
        filhos = list(pasta.Folders)
    except Exception:
        return
    for sub in filhos:
        _andar(sub, nome, acumulado)


def listar_pastas(ns):
    acumulado = []
    for loja in ns.Folders:
        try:
            filhos = list(loja.Folders)
        except Exception:
            continue
        for pasta in filhos:
            _andar(pasta, loja.Name, acumulado)
    return acumulado


def _achar(pastas, alvo):
    alvo_norm = _normalizar(alvo)
    finais = [(n, p) for n, p in pastas if _normalizar(n.split("/")[-1]) == alvo_norm]
    if len(finais) == 1:
        return finais[0]
    if len(finais) > 1:
        print("  AVISO: mais de uma pasta com esse nome:")
        for n, _ in finais:
            print("     ", n)
        return finais[0]
    completos = [(n, p) for n, p in pastas if _normalizar(n) == alvo_norm]
    if completos:
        return completos[0]
    parciais = [(n, p) for n, p in pastas if alvo_norm in _normalizar(n)]
    if len(parciais) == 1:
        return parciais[0]
    return None


def padrao_remessa(raiz):
    """Escolhe o regex do numero da remessa testando contra as pastas reais."""
    raiz = Path(raiz)
    conhecidas = []
    if raiz.is_dir():
        conhecidas = [p.name for p in raiz.iterdir() if p.is_dir()]

    candidatos = [r"\b\d{14}\b", r"\b\d{10,20}\b", r"\b\d{8,}\b"]
    for arquivo in ("outlook_reader.py", "pipeline.py"):
        try:
            texto = Path(arquivo).read_text(encoding="utf-8")
        except OSError:
            continue
        for m in re.finditer(r"[\"']([^\"'\n]{4,60})[\"']", texto):
            trecho = m.group(1)
            if "\\d" in trecho:
                candidatos.append(trecho)

    melhor, acertos = r"\b\d{10,20}\b", -1
    for p in dict.fromkeys(candidatos):
        try:
            n = sum(1 for k in conhecidas if re.search(p, k))
        except re.error:
            continue
        if n > acertos:
            melhor, acertos = p, n
    return melhor, acertos, len(conhecidas)


def coletar(pasta_nome=None, limite=None, previa=False, extensoes=EXTENSOES):
    raiz = Path(PASTA_ANEXOS_PADRAO)
    padrao, acertos, total = padrao_remessa(raiz)
    print("  padrao de remessa:", padrao,
          "| casa", acertos, "de", total, "pasta(s) existente(s)")

    try:
        ns = abrir_outlook()
        pastas = listar_pastas(ns)
    except Exception as e:
        return {"ok": False, "motivo": "Outlook indisponivel: " + str(e)}

    if not pastas:
        return {"ok": False, "motivo": "Nenhuma pasta encontrada no Outlook"}

    if pasta_nome:
        escolhida = _achar(pastas, pasta_nome)
        if escolhida is None:
            return {
                "ok": False,
                "motivo": "Pasta nao encontrada: " + pasta_nome,
                "pastas": [n for n, _ in pastas],
            }
        pastas = [escolhida]
        print("  pasta:", escolhida[0])
    else:
        print("  varrendo", len(pastas), "pasta(s)")

    emails = anexos = pulados = ignorados = 0
    remessas = set()
    erros = 0

    for nome, pasta in pastas:
        try:
            itens = pasta.Items
            total_itens = itens.Count
        except Exception as e:
            print("  AVISO:", nome, "-", e)
            continue

        for i in range(1, total_itens + 1):
            try:
                item = itens.Item(i)
                if item.Class != CLASSE_EMAIL:
                    continue
                assunto = item.Subject or ""
            except Exception:
                continue

            achados = [m.group(0) for m in re.finditer(padrao, assunto)]
            if not achados:
                ignorados += 1
                continue

            remessa = achados[0]
            emails += 1
            remessas.add(remessa)

            try:
                total_anexos = item.Attachments.Count
            except Exception:
                continue

            for j in range(1, total_anexos + 1):
                try:
                    anexo = item.Attachments.Item(j)
                    nome_arq = anexo.FileName
                except Exception:
                    continue
                if not nome_arq.lower().endswith(tuple(extensoes)):
                    continue

                alvo = raiz / remessa / nome_arq
                if alvo.exists():
                    pulados += 1
                    continue
                if previa:
                    anexos += 1
                    continue
                try:
                    alvo.parent.mkdir(parents=True, exist_ok=True)
                    anexo.SaveAsFile(str(alvo))
                    anexos += 1
                except Exception as e:
                    erros += 1
                    print("  ERRO ao salvar", nome_arq, "-", e)

            if limite and emails >= limite:
                print("  limite de", limite, "e-mail(s) atingido")
                break

        if limite and emails >= limite:
            break

    return {
        "ok": True,
        "emails": emails,
        "remessas": len(remessas),
        "anexos": anexos,
        "pulados": pulados,
        "ignorados": ignorados,
        "erros": erros,
        "previa": previa,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Baixa anexos de reembolso do Outlook, sem Streamlit."
    )
    parser.add_argument("--pastas", action="store_true",
                        help="Lista as pastas disponiveis e sai")
    parser.add_argument("--pasta", help="Nome da pasta do Outlook")
    parser.add_argument("--previa", action="store_true",
                        help="So conta, nao grava nada")
    parser.add_argument("--limite", type=int, help="No maximo N e-mails")
    args = parser.parse_args()

    if args.pastas:
        try:
            ns = abrir_outlook()
            pastas = listar_pastas(ns)
        except Exception as e:
            raise SystemExit("Outlook indisponivel: " + str(e))
        print(len(pastas), "pasta(s):")
        for nome, _ in pastas:
            print("  ", nome)
        return

    res = coletar(pasta_nome=args.pasta, limite=args.limite, previa=args.previa)
    print()
    if not res.get("ok"):
        print("FALHOU:", res.get("motivo"))
        if res.get("pastas"):
            print("Pastas disponiveis:")
            for n in res["pastas"]:
                print("  ", n)
        raise SystemExit(1)

    rotulo = "encontrado(s)" if res["previa"] else "baixado(s)"
    print("E-mails:", res["emails"], "| Remessas:", res["remessas"],
          "| Anexos", rotulo + ":", res["anexos"],
          "| Ja existiam:", res["pulados"],
          "| Sem remessa:", res["ignorados"],
          "| Erros:", res["erros"])
    if res["previa"]:
        print("Previa: nada foi gravado. Rode sem --previa para baixar.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrompido pelo usuario.")
'''

PLUG = '''    if args.outlook:
        try:
            import coletar
        except ImportError:
            raise SystemExit("coletar.py nao encontrado nesta pasta.")
        res = coletar.coletar(pasta_nome=args.outlook,
                              limite=args.outlook_limite,
                              previa=args.outlook_previa)
        if not res.get("ok"):
            raise SystemExit("Coleta falhou: " + str(res.get("motivo")))
        if args.outlook_previa:
            return
'''

NOVOS_ARGS = '''    parser.add_argument("--outlook", metavar="PASTA",
                        help="Baixa os anexos dessa pasta do Outlook antes de processar")
    parser.add_argument("--outlook-previa", action="store_true",
                        help="Com --outlook, apenas conta os e-mails")
    parser.add_argument("--outlook-limite", type=int,
                        help="Com --outlook, baixa no maximo N e-mails")
'''

# ---------------------------------------------------------- 1. coletar.py
alvo = Path("coletar.py")
if alvo.exists():
    print("AVISO: coletar.py ja existe — nao sobrescrevi.")
else:
    ast.parse(COLETAR)
    alvo.write_text(COLETAR, encoding="utf-8")
    print("criado: coletar.py")

# ---------------------------------------------------------- 2. lote.py
lote = Path("lote.py")
if not lote.is_file():
    raise SystemExit("ABORTADO: lote.py nao esta nesta pasta.")

raw = lote.read_bytes()
crlf = b"\r\n" in raw
src = raw.decode("utf-8").replace("\r\n", "\n")

if "--outlook" in src:
    print("AVISO: lote.py ja tem --outlook — nada a fazer.")
else:
    ANCORA_ARGS = '''    parser.add_argument("--sim", action="store_true",
                        help="Nao pede confirmacao")
'''
    if src.count(ANCORA_ARGS) != 1:
        raise SystemExit("ABORTADO: ancora dos argumentos encontrada %dx."
                         % src.count(ANCORA_ARGS))
    src = src.replace(ANCORA_ARGS, ANCORA_ARGS + NOVOS_ARGS)

    ANCORA_PARSE = "    args = parser.parse_args()\n"
    if src.count(ANCORA_PARSE) != 1:
        raise SystemExit("ABORTADO: ancora do parse_args encontrada %dx."
                         % src.count(ANCORA_PARSE))
    src = src.replace(ANCORA_PARSE, ANCORA_PARSE + "\n" + PLUG)

    ast.parse(src)
    Path("lote_antes_outlook.py.bak").write_bytes(raw)
    lote.write_bytes(src.replace("\n", "\r\n" if crlf else "\n").encode("utf-8"))
    print("patch aplicado em lote.py (+3 argumentos, coleta antes de processar)")
