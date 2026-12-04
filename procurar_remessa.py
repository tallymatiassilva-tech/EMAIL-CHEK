"""Procura uma remessa em todo o Outlook e mostra o estado no banco.

Uso:
    python procurar_remessa.py 18131502350239

1. busca o numero no assunto E no corpo, em todas as pastas e subpastas;
2. lista os anexos de cada e-mail encontrado e a pasta onde ele esta;
3. mostra o registro da remessa no banco, com status e caminhos gravados.

Somente leitura. Nao grava no Outlook nem no banco.
"""
import sys

import outlook_reader as ol

FILTRO_ASSUNTO = '@SQL="urn:schemas:httpmail:subject" LIKE \'%{n}%\''
MAX_POR_PASTA = 3000


def _varrer(pasta, numero, prefixo, achados, nivel=0):
    if nivel > 8:
        return
    nome = pasta.Name
    caminho = prefixo + "/" + nome if prefixo else nome

    itens = []
    try:
        itens = pasta.Items.Restrict(FILTRO_ASSUNTO.format(n=numero))
    except Exception:
        try:
            itens = pasta.Items
        except Exception:
            itens = []

    try:
        for i, item in enumerate(itens):
            if i >= MAX_POR_PASTA:
                break
            try:
                if getattr(item, "Class", None) != ol.CLASSE_EMAIL:
                    continue
                assunto = item.Subject or ""
                try:
                    corpo = item.Body or ""
                except Exception:
                    corpo = ""
                if numero not in assunto and numero not in corpo:
                    continue
                achados.append(
                    {
                        "pasta": caminho,
                        "assunto": assunto,
                        "em_assunto": numero in assunto,
                        "em_corpo": numero in corpo,
                        "anexos": _anexos(item),
                    }
                )
            except Exception:
                continue
    except Exception as e:
        print("  aviso:", caminho, "-", e)

    try:
        filhas = list(pasta.Folders)
    except Exception:
        filhas = []
    for sub in filhas:
        try:
            _varrer(sub, numero, caminho, achados, nivel + 1)
        except Exception:
            continue


def _anexos(item):
    lista = []
    try:
        total = int(item.Attachments.Count)
    except Exception:
        return lista
    for j in range(1, total + 1):
        try:
            a = item.Attachments.Item(j)
            lista.append(
                (str(a.FileName or ""), str(a.DisplayName or ""))
            )
        except Exception:
            lista.append(("?", "?"))
    return lista


def main():
    if len(sys.argv) < 2:
        raise SystemExit("uso: python procurar_remessa.py <numero>")
    numero = sys.argv[1].strip()

    print("procurando", numero, "em todo o Outlook...")
    ns = ol._conectar()
    achados = []

    for loja in ns.Folders:
        try:
            _varrer(loja, numero, "", achados)
        except Exception as e:
            print("aviso na loja", getattr(loja, "Name", "?"), "-", e)

    print()
    print("=== E-MAILS ENCONTRADOS:", len(achados), "===")
    for n, a in enumerate(achados, 1):
        marca = []
        if a["em_assunto"]:
            marca.append("no assunto")
        if a["em_corpo"]:
            marca.append("no corpo")
        print()
        print("%d) [%s]" % (n, ", ".join(marca)))
        print("   pasta   :", a["pasta"])
        print("   assunto :", a["assunto"][:110])
        print("   anexos  :", len(a["anexos"]))
        for nome, disp in a["anexos"]:
            print("      FileName=%r DisplayName=%r" % (nome, disp))

    so_corpo = [a for a in achados if a["em_corpo"] and not a["em_assunto"]]
    if so_corpo:
        print()
        print("!!! %d e-mail(s) tem o numero so no CORPO." % len(so_corpo))
        print("    Estes sao ignorados pela coleta, que exige o numero no assunto.")
        print("    E' provavel que o comprovante do cliente esteja ai.")

    print()
    print("=== BANCO ===")
    import database as db

    reg = db.buscar_por_remessa(numero)
    if not reg:
        print("remessa nao encontrada no banco.")
        return
    for chave in ("numero_remessa", "status"):
        print("  %-22s %s" % (chave + ":", reg.get(chave)))
    for chave in ("caminho_guia", "caminho_comp_jadlog", "caminho_comp_cliente"):
        valor = reg.get(chave)
        print("  %-22s %s" % (chave + ":", valor or "(vazio)"))
    campos = reg.get("campos_estado")
    if campos:
        print("  campos_estado        :", campos[:300])

    try:
        import pipeline
        pend = pipeline._pendencias_de_documento(reg)
        print()
        print("  pendencias de documento:")
        if not pend:
            print("     nenhuma")
        for p in pend:
            print("     -", p.get("descricao") or p)
    except Exception as e:
        print("  (nao consegui calcular pendencias:", e, ")")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("interrompido")
