"""Mostra como um e-mail especifico entrega o comprovante do cliente.

Uso:
    python diag_corpo.py 18131502350239

Procura o e-mail pelo numero no assunto e imprime o que a mensagem
realmente traz: anexos com nome e tamanho, imagens embutidas no corpo e
o texto do corpo. Nada e alterado no Outlook nem gravado em disco.
"""

from __future__ import annotations

import re
import sys

import pythoncom
import win32com.client

PR_ATTACH_CONTENT_ID = "http://schemas.microsoft.com/mapi/proptag/0x3712001F"
PR_ATTACH_MIME_TAG = "http://schemas.microsoft.com/mapi/proptag/0x370E001F"
PR_ATTACH_SIZE = "http://schemas.microsoft.com/mapi/proptag/0x0E200003"


def conectar():
    pythoncom.CoInitialize()
    return win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")


def achar_pasta(ns, caminho):
    partes = [p for p in caminho.split("/") if p]
    if not partes:
        return None

    def buscar(pasta, resto):
        if not resto:
            return pasta
        alvo = resto[0].strip().upper()
        try:
            for sub in pasta.Folders:
                if sub.Name.strip().upper() == alvo:
                    return buscar(sub, resto[1:])
        except Exception:
            pass
        return None

    for loja in ns.Folders:
        if loja.Name.strip().upper() == partes[0].strip().upper():
            return buscar(loja, partes[1:])
        try:
            for pasta in loja.Folders:
                if pasta.Name.strip().upper() == partes[0].strip().upper():
                    return buscar(pasta, partes[1:])
        except Exception:
            continue
    return None


def prop(anexo, tag):
    try:
        return anexo.PropertyAccessor.GetProperty(tag)
    except Exception:
        return ""


def inspecionar(mensagem):
    print("  assunto:", mensagem.Subject)
    try:
        print("  recebido:", mensagem.ReceivedTime)
    except Exception:
        pass

    try:
        corpo = mensagem.Body or ""
    except Exception:
        corpo = ""
    try:
        html = mensagem.HTMLBody or ""
    except Exception:
        html = ""

    print("  corpo texto:", len(corpo), "caractere(s)")
    print("  corpo html :", len(html), "caractere(s)")
    print("  tags <img> no html:", len(re.findall(r"<img", html, re.I)))

    linhas = [l.strip() for l in corpo.splitlines() if l.strip()]
    if linhas:
        print("  primeiras linhas do corpo:")
        for linha in linhas[:8]:
            print("     ", linha[:120])

    try:
        anexos = mensagem.Attachments
        total = anexos.Count
    except Exception as e:
        print("  ANEXOS: falha ao ler:", e)
        return

    print("  anexos:", total)
    for i in range(1, total + 1):
        try:
            a = anexos.Item(i)
            nome = a.FileName or ""
            disp = a.DisplayName or ""
            cid = prop(a, PR_ATTACH_CONTENT_ID)
            mime = prop(a, PR_ATTACH_MIME_TAG)
            tam = prop(a, PR_ATTACH_SIZE)
            print("     [%d] FileName=%r" % (i, nome))
            print("         DisplayName=%r" % (disp,))
            print("         tamanho=%r  mime=%r" % (tam, mime))
            print("         marcado como inline no corpo=%r" % (cid,))
        except Exception as e:
            print("     [%d] ilegivel: %s" % (i, e))


def main():
    if len(sys.argv) < 2:
        print("uso: python diag_corpo.py <numero_da_remessa>")
        raise SystemExit(2)

    numero = sys.argv[1].strip()
    caminho = input("Pasta do Outlook (ex: Caixa de Entrada/Reembolsos): ").strip()
    if not caminho:
        raise SystemExit("sem pasta informada")

    ns = conectar()
    pasta = achar_pasta(ns, caminho)
    if pasta is None:
        raise SystemExit("pasta nao encontrada: " + caminho)

    print("pasta:", pasta.Name)
    print("procurando", numero, "no assunto")
    print()

    achados = 0
    for item in pasta.Items:
        try:
            if getattr(item, "Class", None) != 43:
                continue
            assunto = item.Subject or ""
        except Exception:
            continue
        if numero not in assunto:
            continue
        achados += 1
        print("E-MAIL", achados)
        inspecionar(item)
        print()

    if not achados:
        print("nenhum e-mail com esse numero nesta pasta.")
        print("rode de novo apontando a subpasta correta.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("interrompido")
