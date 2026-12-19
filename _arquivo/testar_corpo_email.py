"""Testa a coleta do comprovante que vem no corpo do e-mail.

Uso:
    python testar_corpo_email.py

Pergunta a pasta do Outlook e o numero da remessa, procura os e-mails e
mostra: anexos declarados, arquivos salvos, imagens extraidas do corpo e
como o classificador entende cada um.

Nao grava no banco. Nao altera nada no Outlook.
Os arquivos de teste ficam em _teste_corpo/<remessa>.
"""
from pathlib import Path
import shutil

import outlook_reader as ol
from config import TipoDoc
from document_classifier import classificar


def main():
    caminho = input("Pasta do Outlook (ex: Caixa de Entrada/REEMBOLSO): ").strip()
    numero = input("Numero da remessa: ").strip()
    if not caminho or not numero:
        raise SystemExit("informe a pasta e o numero")

    ns = ol._conectar()
    raiz = ol._localizar_pasta_por_caminho(ns, caminho)
    if raiz is None:
        raise SystemExit("pasta nao encontrada: " + caminho)

    destino = Path("_teste_corpo") / numero
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)

    achados = 0
    for item in raiz.Items:
        try:
            if getattr(item, "Class", None) != ol.CLASSE_EMAIL:
                continue
            assunto = item.Subject or ""
        except Exception:
            continue
        if numero not in assunto:
            continue

        achados += 1
        print()
        print("E-MAIL", achados, "|", assunto[:90])
        try:
            print("  anexos declarados:", item.Attachments.Count)
            html = item.HTMLBody or ""
            print("  base64 no html:", html.count("base64,"))
        except Exception as e:
            print("  falha ao ler a mensagem:", e)

        rel = {}
        try:
            salvos = ol._salvar_anexos(item, destino, rel)
        except Exception as e:
            print("  ERRO ao salvar:", e)
            salvos = []

        print("  salvos:", len(salvos), "| do corpo:", rel.get("corpo", 0))
        for f in salvos:
            try:
                tipo, conf = classificar(f)
            except Exception as e:
                tipo, conf = "erro: %s" % e, 0.0
            marca = "  <== COMPROVANTE DO CLIENTE" if tipo == TipoDoc.COMP_CLIENTE else ""
            print("    %-26s %8d bytes -> %s (%.1f%%)%s" % (
                f.name, f.stat().st_size, tipo, conf, marca))
        for falha in rel.get("falhas") or []:
            print("    FALHA:", falha)

    if not achados:
        print("nenhum e-mail com", numero, "nesta pasta.")
        return
    print()
    print("arquivos de teste em:", destino)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("interrompido")
