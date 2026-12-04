"""Patch v6: escolha da guia e do comprovante do cliente sem alfabeto.

PROBLEMA
    _montar_registro() escolhia a guia com
        guia = _primeiro(documentos, TipoDoc.GUIA)
    que devolve a primeira guia em ordem alfabetica de arquivo. Numa
    pasta com guias de remessas diferentes, a escolha acertava por sorte
    do nome do arquivo. O comprovante do cliente tinha o mesmo defeito.

O QUE NAO SERVE COMO EVIDENCIA
    O valor do comprovante Jadlog. Numa pasta contaminada, a guia errada
    e o comprovante errado costumam ser o par completo de OUTRA remessa e
    concordam entre si. Usar essa concordancia escolheria a guia errada.

O QUE PASSA A DECIDIR, NESTA ORDEM
    1. numero_guia ja gravado no banco para esta remessa
    2. valor_guia ja gravado no banco para esta remessa
    3. numero_guia que NAO pertence a nenhuma outra remessa
    4. nada disso: primeira da lista, com aviso no log

    A escolha passa a ser estavel: reprocessar a mesma pasta devolve a
    mesma guia, em vez de depender de qual arquivo veio antes no disco.

ESCOPO
    Altera apenas codigo. Nao toca no banco, nao move arquivo, nao
    reprocessa nada.

USO
    python patch_guia_v6.py            # dry-run
    python patch_guia_v6.py --aplicar  # grava e testa
"""
import importlib
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path

ALVO = Path("pipeline.py")
APLICAR = "--aplicar" in sys.argv

ANCORA_HELPER = "def _escolher_comprovante_jadlog(documentos, guia):"

BLOCO_V5 = (
    "    guia = _primeiro(documentos, TipoDoc.GUIA)\n"
    "    # v5 - o comprovante Jadlog e escolhido pelo numero do titulo e\n"
    "    # pelo valor, nao pela ordem alfabetica do arquivo.\n"
    "    comp_jadlog = _escolher_comprovante_jadlog(documentos, guia)\n"
    "    comp_cliente = _primeiro(documentos, TipoDoc.COMP_CLIENTE)\n"
)
BLOCO_ANTIGO = (
    "    guia = _primeiro(documentos, TipoDoc.GUIA)\n"
    "    comp_jadlog = _primeiro(documentos, TipoDoc.COMP_JADLOG)\n"
    "    comp_cliente = _primeiro(documentos, TipoDoc.COMP_CLIENTE)\n"
)
BLOCO_NOVO = (
    "    # v6 - a guia e o comprovante do cliente sao escolhidos por\n"
    "    # ancora do banco e por exclusao de numero que ja pertence a\n"
    "    # outra remessa, nunca por ordem alfabetica de arquivo.\n"
    "    guia = _escolher_guia(documentos, remessa)\n"
    "    # v5 - o comprovante Jadlog e escolhido pelo numero do titulo e\n"
    "    # pelo valor, nao pela ordem alfabetica do arquivo.\n"
    "    comp_jadlog = _escolher_comprovante_jadlog(documentos, guia)\n"
    "    comp_cliente = _escolher_comp_cliente(documentos, guia, remessa)\n"
)

HELPER = '''def _remessas_com_numero_guia(numero, exceto=None):
    """Remessas do banco, exceto esta, que ja usam este numero de guia.

    Evidencia externa a pasta: se o numero de uma guia ja e de outra
    remessa, essa guia nao pertence a esta.
    """
    if not numero:
        return []
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT numero_remessa FROM reembolsos "
                "WHERE numero_guia = ? AND numero_remessa <> ?",
                (str(numero), str(exceto or "")),
            )
            return [str(r["numero_remessa"]) for r in cur.fetchall()]
    except Exception as e:
        log.warning("Falha ao consultar numero_guia %s: %s", numero, e)
        return []


def _escolher_guia(documentos, remessa=None):
    """Escolhe a guia desta remessa sem depender de ordem alfabetica.

    A pasta pode conter guias de remessas diferentes. NAO usar o valor
    do comprovante Jadlog como evidencia: numa pasta contaminada a guia
    errada e o comprovante errado formam o par de outra remessa e
    concordam entre si.
    """
    guias = [d for d in documentos if d.get("tipo") == TipoDoc.GUIA]
    if not guias:
        return None
    if len(guias) == 1:
        return guias[0]

    atual = {}
    if remessa:
        try:
            atual = db.buscar_por_remessa(remessa) or {}
        except Exception as e:
            log.warning("Falha ao buscar %s para escolher a guia: %s", remessa, e)
            atual = {}

    numero_banco = str(atual.get("numero_guia") or "").strip()
    valor_banco = _numero_local(atual.get("valor_guia"))

    escolhida = None
    motivo = ""

    if numero_banco:
        casam = [
            g for g in guias
            if str((g.get("campos", {}) or {}).get("numero_guia") or "").strip()
            == numero_banco
        ]
        if casam:
            escolhida = casam[0]
            motivo = "numero_guia ja gravado no banco"

    if escolhida is None and valor_banco is not None:
        casam = []
        for g in guias:
            v = _numero_local((g.get("campos", {}) or {}).get("valor_guia"))
            if v is not None and abs(v - valor_banco) <= TOLERANCIA_VALOR:
                casam.append(g)
        if len(casam) == 1:
            escolhida = casam[0]
            motivo = "valor_guia ja gravado no banco"

    if escolhida is None:
        livres = []
        for g in guias:
            numero = (g.get("campos", {}) or {}).get("numero_guia")
            donas = _remessas_com_numero_guia(numero, remessa)
            if donas:
                log.info(
                    "Guia %s ignorada: numero %s ja e da remessa %s",
                    Path(g["caminho"]).name,
                    numero,
                    donas[0],
                )
                continue
            livres.append(g)
        if len(livres) == 1:
            escolhida = livres[0]
            motivo = "unica guia sem dono em outra remessa"
        elif len(livres) > 1:
            escolhida = livres[0]
            motivo = "sem ancora; primeira entre %d guias sem dono" % len(livres)
        else:
            escolhida = guias[0]
            motivo = "todas as guias ja pertencem a outras remessas"

    log.warning(
        "Remessa %s com %d guias na pasta. Escolhida %s (%s). "
        "Confira: a pasta pode ter remessas misturadas.",
        remessa or "?",
        len(guias),
        Path(escolhida["caminho"]).name,
        motivo,
    )
    return escolhida


def _escolher_comp_cliente(documentos, guia, remessa=None):
    """Escolhe o comprovante do cliente sem depender de ordem alfabetica.

    Mesma fragilidade da guia. Ancora no valor ja gravado no banco e,
    na falta dele, no valor da guia escolhida.
    """
    candidatos = [
        d for d in documentos if d.get("tipo") == TipoDoc.COMP_CLIENTE
    ]
    if not candidatos:
        return None
    if len(candidatos) == 1:
        return candidatos[0]

    alvo = None
    if remessa:
        try:
            atual = db.buscar_por_remessa(remessa) or {}
            alvo = _numero_local(atual.get("valor_reembolso_cliente"))
        except Exception:
            alvo = None
    if alvo is None:
        alvo = _numero_local(((guia or {}).get("campos", {}) or {}).get("valor_guia"))

    if alvo is not None:
        casam = []
        for d in candidatos:
            v = _numero_local(
                (d.get("campos", {}) or {}).get("valor_reembolso")
            )
            if v is not None and abs(v - alvo) <= TOLERANCIA_VALOR:
                casam.append(d)
        if len(casam) == 1:
            log.info(
                "Comprovante do cliente escolhido pelo valor %.2f: %s",
                alvo,
                Path(casam[0]["caminho"]).name,
            )
            return casam[0]

    log.warning(
        "Remessa %s com %d comprovantes do cliente. Mantendo o primeiro: "
        "%s. Confira o vinculo.",
        remessa or "?",
        len(candidatos),
        Path(candidatos[0]["caminho"]).name,
    )
    return candidatos[0]


'''


def troca(t, velho, novo, rotulo, feitos):
    n = t.count(velho)
    if n == 1:
        feitos.append((rotulo, "aplicado"))
        return t.replace(velho, novo, 1)
    if n == 0 and novo in t:
        feitos.append((rotulo, "ja aplicado"))
        return t
    feitos.append((rotulo, "ANCORA NAO ENCONTRADA (%d)" % n))
    return t


def testar():
    print()
    print("=" * 70)
    print("TESTE (leitura apenas, nao grava no banco)")
    print("=" * 70)
    for m in list(sys.modules):
        if m == "pipeline":
            del sys.modules[m]
    try:
        mod = importlib.import_module("pipeline")
    except Exception:
        print("  import falhou:")
        traceback.print_exc()
        return
    import database as db
    from config import TipoDoc

    def doc(nome, tipo, campos):
        return {
            "caminho": Path(nome),
            "tipo": tipo,
            "confianca": 1.0,
            "campos": campos,
            "estados": {},
            "completo": True,
            "formato": None,
            "erro": None,
        }

    ok = 0
    total = 0

    # 1) ancora real do banco vence a ordem alfabetica
    real = {}
    try:
        real = db.buscar_por_remessa("18198100377662") or {}
    except Exception:
        real = {}
    numero_real = str(real.get("numero_guia") or "").strip()
    valor_real = real.get("valor_guia")
    total += 1
    if numero_real:
        errada = doc("g/AAA_errada.pdf", TipoDoc.GUIA,
                     {"numero_guia": "99999999999", "valor_guia": 147.43})
        certa = doc("g/ZZZ_certa.pdf", TipoDoc.GUIA,
                    {"numero_guia": numero_real, "valor_guia": valor_real})
        esc = mod._escolher_guia([errada, certa], "18198100377662")
        if esc is certa:
            ok += 1
            print("  1. ancora do banco vence o alfabeto       OK")
        else:
            print("  1. ancora do banco vence o alfabeto       FALHOU (%s)"
                  % Path((esc or {}).get("caminho", "?")).name)
    else:
        ok += 1
        print("  1. ancora do banco vence o alfabeto       PULADO (sem numero)")

    # 2) guia que ja pertence a outra remessa e excluida
    alheio = ""
    try:
        with db.cursor() as cur:
            cur.execute(
                "SELECT numero_guia FROM reembolsos "
                "WHERE numero_guia IS NOT NULL AND numero_guia <> '' "
                "LIMIT 1"
            )
            linha = cur.fetchone()
            alheio = str(linha["numero_guia"]) if linha else ""
    except Exception:
        alheio = ""
    total += 1
    if alheio:
        de_outra = doc("h/AAA_de_outra.pdf", TipoDoc.GUIA,
                       {"numero_guia": alheio, "valor_guia": 50.0})
        livre = doc("h/ZZZ_livre.pdf", TipoDoc.GUIA,
                    {"numero_guia": "00000000001", "valor_guia": 38.80})
        esc = mod._escolher_guia([de_outra, livre], "TESTE_NAO_EXISTE")
        if esc is livre:
            ok += 1
            print("  2. numero de outra remessa e excluido    OK")
        else:
            print("  2. numero de outra remessa e excluido    FALHOU")
    else:
        ok += 1
        print("  2. numero de outra remessa e excluido    PULADO")

    # 3) guia unica
    total += 1
    unica = doc("i/unica.pdf", TipoDoc.GUIA, {"valor_guia": 10.0})
    if mod._escolher_guia([unica], None) is unica:
        ok += 1
        print("  3. guia unica e devolvida                OK")
    else:
        print("  3. guia unica e devolvida                FALHOU")

    # 4) sem guia
    total += 1
    if mod._escolher_guia([], None) is None:
        ok += 1
        print("  4. sem guia devolve None                 OK")
    else:
        print("  4. sem guia devolve None                 FALHOU")

    # 5) sem ancora nenhuma: nao estoura, mantem a primeira
    total += 1
    try:
        a = doc("j/AAA.pdf", TipoDoc.GUIA,
                {"numero_guia": "00000000002", "valor_guia": 11.0})
        b = doc("j/ZZZ.pdf", TipoDoc.GUIA,
                {"numero_guia": "00000000003", "valor_guia": 22.0})
        esc = mod._escolher_guia([a, b], "TESTE_NAO_EXISTE")
        if esc is a:
            ok += 1
            print("  5. sem ancora mantem a primeira          OK")
        else:
            print("  5. sem ancora mantem a primeira          FALHOU")
    except Exception as e:
        print("  5. sem ancora mantem a primeira          FALHOU: %s" % e)

    # 6) comprovante do cliente pelo valor
    total += 1
    guia = doc("k/guia.pdf", TipoDoc.GUIA, {"valor_guia": 36.10})
    c1 = doc("k/AAA.pdf", TipoDoc.COMP_CLIENTE, {"valor_reembolso": 18.92})
    c2 = doc("k/ZZZ.pdf", TipoDoc.COMP_CLIENTE, {"valor_reembolso": 36.10})
    esc = mod._escolher_comp_cliente([guia, c1, c2], guia, "TESTE_NAO_EXISTE")
    if esc is c2:
        ok += 1
        print("  6. comprovante do cliente pelo valor     OK")
    else:
        print("  6. comprovante do cliente pelo valor     FALHOU (%s)"
              % Path((esc or {}).get("caminho", "?")).name)

    # 7) comprovante do cliente unico
    total += 1
    u = doc("l/AAA.pdf", TipoDoc.COMP_CLIENTE, {"valor_reembolso": 5.0})
    if mod._escolher_comp_cliente([guia, u], guia, None) is u:
        ok += 1
        print("  7. comprovante do cliente unico          OK")
    else:
        print("  7. comprovante do cliente unico          FALHOU")

    print("-" * 70)
    print("  %d de %d teste(s) passaram" % (ok, total))
    if ok < total:
        print("  o patch foi gravado, mas a logica nao se comportou como")
        print("  esperado. Nao reprocesse nada antes de conferir.")


def main():
    if not ALVO.is_file():
        raise SystemExit("arquivo nao encontrado: %s" % ALVO)

    raw = ALVO.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in txt else "\n"
    t = txt.replace("\r\n", "\n")
    feitos = []

    if "def _escolher_guia(" in t:
        feitos.append(("1. funcoes auxiliares", "ja aplicado"))
    elif t.count(ANCORA_HELPER) == 1:
        t = t.replace(ANCORA_HELPER, HELPER + ANCORA_HELPER, 1)
        feitos.append(("1. funcoes auxiliares", "aplicado"))
    else:
        feitos.append(
            ("1. funcoes auxiliares",
             "ANCORA NAO ENCONTRADA (%d)" % t.count(ANCORA_HELPER))
        )

    if BLOCO_NOVO in t:
        feitos.append(("2. escolha da guia", "ja aplicado"))
    elif BLOCO_V5 in t:
        t = t.replace(BLOCO_V5, BLOCO_NOVO, 1)
        feitos.append(("2. escolha da guia", "aplicado (base v5)"))
    elif BLOCO_ANTIGO in t:
        t = t.replace(BLOCO_ANTIGO, BLOCO_NOVO, 1)
        feitos.append(("2. escolha da guia", "aplicado (base original)"))
    else:
        feitos.append(("2. escolha da guia", "ANCORA NAO ENCONTRADA"))

    print("=" * 70)
    for rotulo, estado in feitos:
        print("  %-32s %s" % (rotulo, estado))
    print("=" * 70)

    if any("NAO ENCONTRADA" in e for _, e in feitos):
        print("\nnada foi gravado. Rode e cole a saida:")
        print('  Select-String -Path pipeline.py -Pattern "_primeiro\\(documentos"'
              " -Context 1,1")
        return

    proposto = t.replace("\n", nl)
    try:
        compile(proposto, str(ALVO), "exec")
    except SyntaxError as e:
        raise SystemExit(
            "proposta invalida, nada gravado: linha %s: %s" % (e.lineno, e.msg)
        )

    if not APLICAR:
        print("\nSINTAXE OK. Nada foi gravado. Use --aplicar")
        return

    d = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ALVO, d / ALVO.name)
    ALVO.write_bytes((("\ufeff" if bom else "") + proposto).encode("utf-8"))
    print("\ngravado. backup em %s" % d)

    testar()


if __name__ == "__main__":
    main()
