@'
"""Reprocessa em lotes as remessas que precisam ser relidas.

SEGURANCA
- So entram remessas com status AGUARDANDO ou INCOMPLETA.
- CONFERIDO, REVISAO_MANUAL, divergencias e correcoes manuais
  ficam intactas: elas nunca entram na fila.
- O controle .reprocessamento.json permite parar e continuar
  exatamente de onde parou.
- Sem --gravar, roda em DRY-RUN: mostra o que mudaria, sem
  tocar no banco.

USO
    python reprocessar_lotes.py                # dry-run, 20 remessas
    python reprocessar_lotes.py --lote 5       # dry-run, 5 remessas
    python reprocessar_lotes.py --gravar       # grava de verdade
    python reprocessar_lotes.py --reset        # zera o controle
"""
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

import database as db
import pipeline as pl
from config import Status, TipoDoc
from pdf_reader import extrair_por_tipo

CONTROLE = Path(".reprocessamento.json")
TAMANHO_LOTE = 20
DRY_RUN = "--gravar" not in sys.argv
STATUS_ALVO = (Status.AGUARDANDO, Status.INCOMPLETA)

# campo no banco -> campo devolvido pelo extrator da guia
PARES = (
    ("valor_guia", "valor_guia"),
    ("data_vencimento", "data_vencimento"),
    ("data_emissao", "data_emissao"),
    ("cnpj_guia", "cnpj"),
    ("numero_guia", "numero_guia"),
    ("numero_nf", "numero_nf"),
    ("tributo", "tributo"),
    ("cliente", "cliente"),
)


def ler_argumentos():
    global TAMANHO_LOTE
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--lote" and i + 1 < len(args):
            try:
                TAMANHO_LOTE = max(1, int(args[i + 1]))
            except ValueError:
                print("valor de --lote invalido, usando", TAMANHO_LOTE)


def carregar_controle():
    if CONTROLE.is_file():
        try:
            dados = json.loads(CONTROLE.read_text(encoding="utf-8"))
            if isinstance(dados, dict):
                return {
                    "ultima": str(dados.get("ultima") or ""),
                    "feitas": int(dados.get("feitas") or 0),
                }
        except Exception:
            print("controle ilegivel, comecando do inicio")
    return {"ultima": "", "feitas": 0}


def salvar_controle(dados):
    CONTROLE.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def ler_registro(remessa):
    with db.cursor() as cur:
        cur.execute(
            "SELECT * FROM reembolsos WHERE numero_remessa = ?", (remessa,)
        )
        linha = cur.fetchone()
    return dict(linha) if linha else None


def listar_alvo():
    marcadores = ",".join("?" for _ in STATUS_ALVO)
    with db.cursor() as cur:
        cur.execute(
            "SELECT numero_remessa FROM reembolsos "
            "WHERE caminho_guia IS NOT NULL "
            "AND status IN (" + marcadores + ") "
            "ORDER BY numero_remessa",
            STATUS_ALVO,
        )
        return [r["numero_remessa"] for r in cur.fetchall()]


def diferencas(antes, depois):
    """Compara dois dicionarios de registro e devolve o que mudou."""
    saida = []
    for campo in dict(PARES).keys():
        a = antes.get(campo)
        d = depois.get(campo)
        if str(a or "") != str(d or ""):
            saida.append((campo, a, d))
    return saida


def extrair_guia(pasta):
    """Le a guia da pasta e devolve os campos, ou None."""
    arquivos = pl._listar_documentos(pasta)
    grupos = pl._separar_por_tipo(arquivos)
    guias = grupos.get(TipoDoc.GUIA) or []
    if not guias:
        return None
    return extrair_por_tipo(guias[0]["caminho"], TipoDoc.GUIA)


def main():
    ler_argumentos()

    if "--reset" in sys.argv:
        if CONTROLE.is_file():
            CONTROLE.unlink()
        print("controle apagado. a proxima execucao comeca do inicio.")
        return

    todas = listar_alvo()
    if not todas:
        print("nenhuma remessa em AGUARDANDO ou INCOMPLETA com guia.")
        return

    ctrl = carregar_controle()
    restantes = [r for r in todas if r > ctrl["ultima"]]
    lote = restantes[:TAMANHO_LOTE]

    print("remessas na fila:  " + str(len(todas)))
    print("ja processadas:    " + str(ctrl["feitas"]))
    print("neste lote:        " + str(len(lote)))
    print("restantes depois:  " + str(max(0, len(restantes) - len(lote))))
    print("modo:              " + ("DRY-RUN, nada sera gravado" if DRY_RUN else "GRAVANDO"))
    print()

    if not lote:
        print("nada a fazer. use --reset para comecar de novo.")
        return

    inicio = time.time()
    com_mudanca = 0
    sem_pasta = 0
    sem_guia = 0
    erros = 0
    tempos = []

    for i, rem in enumerate(lote, 1):
        marca = time.time()
        antes = ler_registro(rem)
        print("[" + str(i) + "/" + str(len(lote)) + "] " + rem)

        if not antes:
            print("   registro sumiu do banco, pulando")
            erros += 1
            continue

        pasta = Path(antes["caminho_guia"]).parent
        if not pasta.is_dir():
            print("   pasta nao encontrada: " + str(pasta))
            sem_pasta += 1
            continue

        if DRY_RUN:
            dados = extrair_guia(pasta)
            if dados is None:
                print("   sem guia reconhecida na pasta")
                sem_guia += 1
                continue
            depois = dict(antes)
            for campo_banco, campo_novo in PARES:
                depois[campo_banco] = dados.get(campo_novo)
            difs = diferencas(antes, depois)
        else:
            try:
                pl.processar_remessa(pasta, rem)
            except Exception as e:
                print("   falhou ao gravar: " + str(e))
                erros += 1
                continue
            depois = ler_registro(rem)
            difs = diferencas(antes, depois) if depois else []

        if difs:
            com_mudanca += 1
            for campo, a, d in difs:
                print("   " + campo + ": " + str(a) + " -> " + str(d))
        else:
            print("   nada muda")

        tempos.append(time.time() - marca)

    if not DRY_RUN:
        ctrl["ultima"] = lote[-1]
        ctrl["feitas"] += len(lote)
        salvar_controle(ctrl)

    gasto = time.time() - inicio
    print()
    print("lido com sucesso:   " + str(len(tempos)) + " de " + str(len(lote)))
    print("com mudanca:        " + str(com_mudanca))
    print("sem pasta:          " + str(sem_pasta))
    print("sem guia legivel:   " + str(sem_guia))
    print("erros:              " + str(erros))
    print("tempo do lote:      %.0f s" % gasto)

    if tempos:
        media = sum(tempos) / len(tempos)
        sobrou = max(0, len(restantes) - len(lote))
        print("media por remessa:  %.1f s" % media)
        print("projecao restante:  %.0f min" % (media * sobrou / 60))
        if not DRY_RUN:
            print("gravou ate:         " + ctrl["ultima"])


if __name__ == "__main__":
    main()
'@ | Set-Content -Encoding utf8 reprocessar_lotes.py

python reprocessar_lotes.py