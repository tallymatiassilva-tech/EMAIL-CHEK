"""Vincula o comprovante do cliente a remessa, lendo as pastas do Outlook.

Uso:
    python vincular_comprovante.py 18131502350239
    python vincular_comprovante.py 18131502350239 --reprocessar
    python vincular_comprovante.py todas [--reprocessar]

Para cada remessa sem comprovante do cliente, procura no Outlook os
e-mails cujo assunto cite o numero da remessa, salva os anexos em uma
pasta temporaria, classifica cada um e copia para a pasta da remessa
apenas o que o classificador confirmar como COMPROVANTE_REEMBOLSO.

Filtros que evitam lixo:
- extensao precisa ser documento (PDF, imagem ou planilha);
- imagem menor que 15 KB e' assinatura de e-mail, descartada;
- nome iniciado por ~WRD e' assinatura, descartado;
- so entra o arquivo classificado como comprovante do cliente.

Somente leitura no Outlook. Nao grava nada fora da pasta da remessa.
"""
import hashlib
import shutil
import sys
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
NIVEL_MAX = 8
ASSINATURA = ("~wrd",)
FILTRO_ASSUNTO = '@SQL="urn:schemas:httpmail:subject" LIKE \'%{n}%\''
SEM_COMPROVANTE = (Status.AGUARDANDO, Status.INCOMPLETA)


def _varrer(pasta, numero, prefixo, achados, nivel=0):
    """Acumula e-mails cujo assunto cite o numero da remessa."""
    if nivel > NIVEL_MAX:
        return
    caminho = prefixo + "/" + pasta.Name if prefixo else pasta.Name

    try:
        itens = pasta.Items.Restrict(FILTRO_ASSUNTO.format(n=numero))
    except Exception:
        itens = []

    try:
        for item in itens:
            try:
                if getattr(item, "Class", None) != ol.CLASSE_EMAIL:
                    continue
                achados.append((caminho, item.Subject or "", item))
            except Exception:
                continue
    except Exception:
        pass

    try:
        filhas = list(pasta.Folders)
    except Exception:
        filhas = []
    for sub in filhas:
        try:
            _varrer(sub, numero, caminho, achados, nivel + 1)
        except Exception:
            continue


def _anexos(item, temp):
    """Salva os anexos candidatos de um e-mail na pasta temporaria."""
    salvos = []
    try:
        anexos = item.Attachments
        total = int(anexos.Count)
    except Exception:
        return salvos

    for i in range(1, total + 1):
        try:
            a = anexos.Item(i)
            nome = str(a.FileName or "") or "anexo_%02d" % i
            try:
                tam = int(a.Size)
            except Exception:
                tam = 0
        except Exception:
            continue

        ext = Path(nome).suffix.lower()
        if ext not in EXT_OK:
            continue
        if tam and tam < MIN_BYTES:
            continue
        if nome.lower().startswith(ASSINATURA):
            continue

        alvo = temp / ("%02d_%s" % (i, nome))
        if alvo.exists():
            alvo = temp / ("%02d_%s" % (i, nome.replace(".", "_.")))
        try:
            a.SaveAsFile(str(alvo))
        except Exception as e:
            print("      falha ao salvar %s: %s" % (nome, e))
            continue
        salvos.append(alvo)

    return salvos


def _procurar(numero, temp):
    """Devolve (arquivo, pasta_de_origem) do comprovante do cliente."""
    ns = ol._conectar()
    achados = []
    for loja in ns.Folders:
        try:
            _varrer(loja, numero, "", achados)
        except Exception as e:
            print("   aviso:", getattr(loja, "Name", "?"), "-", e)

    if not achados:
        return None, "nenhum e-mail com o numero no assunto"

    print("   e-mails citando o numero:", len(achados))

    for pasta, assunto, item in achados:
        print("    -", pasta[-45:], "|", assunto[:55])
        for f in _anexos(item, temp):
            try:
                tipo, conf = classificar(f)
            except Exception as e:
                print("        ? %s (erro: %s)" % (f.name[:40], e))
                continue
            marca = "  <== VINCULAR" if tipo == TipoDoc.COMP_CLIENTE else ""
            print("        %-40s %s (%.0f%%)%s" % (f.name[:40], tipo, conf, marca))
            if tipo == TipoDoc.COMP_CLIENTE:
                return f, pasta

    return None, "anexos encontrados, nenhum reconhecido como comprovante do cliente"


def _hash(caminho):
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _vincular(numero, reprocessar):
    """Procura e, se achar, copia o comprovante para a pasta da remessa."""
    registro = db.buscar_por_remessa(numero)
    if not registro:
        print("   remessa nao esta no banco, ignorada")
        return False
    if registro.get("caminho_comp_cliente"):
        print("   ja tem comprovante vinculado")
        return False

    temp = Path("_vinculo_temp", numero).resolve()
    if temp.exists():
        shutil.rmtree(temp)
    temp.mkdir(parents=True, exist_ok=True)

    achado, motivo = _procurar(numero, temp)

    if not achado:
        print("   nao vinculado:", motivo)
        return False

    destino = Path(PASTA_ANEXOS_PADRAO).resolve() / numero
    destino.mkdir(parents=True, exist_ok=True)

    nome_base = achado.name.split("_", 1)[-1]
    alvo = destino / ("comprovante_cliente_" + nome_base)
    if alvo.exists():
        if _hash(alvo) == _hash(achado):
            print("   comprovante identico ja estava na pasta:", alvo.name)
        else:
            n = 1
            while alvo.exists():
                alvo = destino / (
                    "comprovante_cliente_%d%s" % (n, achado.suffix)
                )
                n += 1
            shutil.copy2(achado, alvo)
            print("   copiado para", alvo.name)
    else:
        shutil.copy2(achado, alvo)
        print("   copiado para", alvo.name)

    if reprocessar:
        import pipeline
        print("   reprocessando a remessa...")
        try:
            res = pipeline.processar_remessa(destino, numero)
            print("   ok:", res.get("ok"), "|", res.get("motivo", "processado"))
        except Exception as e:
            print("   reprocessamento falhou:", e)

    return True


def _pendentes():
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


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    reprocessar = "--reprocessar" in sys.argv

    if not args:
        print("uso: python vincular_comprovante.py <numero> [--reprocessar]")
        print("     python vincular_comprovante.py todas [--reprocessar]")
        return

    if args[0].lower() == "todas":
        numeros = _pendentes()
        print("remessas sem comprovante do cliente:", len(numeros))
    else:
        numeros = [args[0].strip()]

    vinculados = 0
    for n, numero in enumerate(numeros, 1):
        print()
        print("[%d/%d] remessa %s" % (n, len(numeros), numero))
        try:
            if _vincular(numero, reprocessar):
                vinculados += 1
        except Exception as e:
            print("   ERRO:", e)

    print()
    print("vinculados:", vinculados, "de", len(numeros))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("interrompido")
