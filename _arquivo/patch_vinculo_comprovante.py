"""Patch: escolher o comprovante Jadlog da propria remessa. v1

PROBLEMA
    _montar_registro() escolhia o comprovante Jadlog com
    _primeiro(documentos, TipoDoc.COMP_JADLOG), que devolve o primeiro
    em ordem alfabetica de arquivo. Quando a pasta tem mais de um
    comprovante, a remessa fica ligada ao comprovante de outra pessoa e
    o resultado aparece como DIVERGENCIA_VALOR.

    Caso medido: 18121605216946 tem MARCOS EVANGELISTA2.pdf (R$ 719,77)
    e MARCOS EVANGELISTA4.pdf (R$ 220,70). O 2 vem antes do 4, e a
    remessa ficou com o comprovante de R$ 719,77.

CORRECAO
    _escolher_comprovante_jadlog() escolhe nesta ordem:
      1. numero do titulo (numero_guia da guia x nosso_numero do boleto)
      2. valor (valor_guia x valor_pago_jadlog)
      3. o primeiro da lista, como antes, com aviso no log

    O numero do titulo e o criterio forte: nao depende de valor, nao
    depende de ordem de arquivo e nao sofre com pagamento agrupado.
    Sem ele, o valor resolve os casos comuns. Sem os dois, nada muda em
    relacao ao comportamento atual.

EXTRA
    _avisar_guias_conflitantes() registra no log quando a pasta tem
    guias de valores diferentes, sinal de remessas misturadas na
    importacao.

NAO FAZ
    nao altera banco, nao move arquivo, nao reprocessa nada. So muda o
    codigo. As remessas ja gravadas continuam com o valor antigo ate
    serem reprocessadas.

USO
    python patch_vinculo_comprovante.py            # dry-run
    python patch_vinculo_comprovante.py --aplicar  # grava e testa
"""
import importlib
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path

ALVO = Path("pipeline.py")
APLICAR = "--aplicar" in sys.argv

ANCORA_MONTAR = (
    "def _montar_registro(remessa: str, documentos: list[dict], "
    "conferencia: dict) -> dict:"
)

BLOCO_VELHO = (
    "    guia = _primeiro(documentos, TipoDoc.GUIA)\n"
    "    comp_jadlog = _primeiro(documentos, TipoDoc.COMP_JADLOG)\n"
    "    comp_cliente = _primeiro(documentos, TipoDoc.COMP_CLIENTE)\n"
)
BLOCO_NOVO = (
    "    guia = _primeiro(documentos, TipoDoc.GUIA)\n"
    "    # v5 - o comprovante Jadlog e escolhido pelo numero do titulo e\n"
    "    # pelo valor, nao pela ordem alfabetica do arquivo.\n"
    "    comp_jadlog = _escolher_comprovante_jadlog(documentos, guia)\n"
    "    comp_cliente = _primeiro(documentos, TipoDoc.COMP_CLIENTE)\n"
    "    # v5 - registra no log quando a pasta tem guias de valores\n"
    "    # diferentes (remessas misturadas na importacao).\n"
    "    _avisar_guias_conflitantes(remessa, documentos)\n"
)

HELPER = '''def _numero_local(v):
    """Valor numerico, ou None. Tolerante a texto e a virgula."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _so_digitos(v):
    if v is None or v == "":
        return ""
    return "".join(c for c in str(v) if c.isdigit())


def _variantes_titulo(s):
    """Formas plausiveis do mesmo numero de titulo.

    O titulo aparece como 00026380982 na guia e como 026380982-3 ou
    00026380982 no boleto. Sem essas variantes a comparacao falha por
    zero a esquerda ou por digito verificador.
    """
    out = {s}
    if len(s) > 1:
        out.add(s[:-1])
    if len(s) > 2:
        out.add(s[:-2])
    sem_zero = s.lstrip("0")
    if sem_zero:
        out.add(sem_zero)
        if len(sem_zero) > 1:
            out.add(sem_zero[:-1])
    return set(x for x in out if len(x) >= 7)


def _mesmo_titulo(a, b):
    """Diz se dois numeros apontam para o mesmo titulo."""
    da = _so_digitos(a)
    dd = _so_digitos(b)
    if not da or not dd:
        return False
    if da == dd:
        return True
    if _variantes_titulo(da) & _variantes_titulo(dd):
        return True
    menor, maior = (da, dd) if len(da) <= len(dd) else (dd, da)
    return len(menor) >= 7 and menor in maior


def _escolher_comprovante_jadlog(documentos, guia):
    """Escolhe o comprovante Jadlog que pertence a esta guia.

    A pasta de uma remessa pode ter mais de um comprovante Jadlog.
    Antes a escolha era o primeiro em ordem alfabetica, o que ligava a
    remessa ao comprovante de outra pessoa.

    A ordem de escolha e:
      1. numero do titulo (numero_guia da guia x nosso_numero do boleto)
      2. valor (valor_guia x valor_pago_jadlog)
      3. o primeiro da lista, como antes, com aviso no log
    """
    candidatos = [
        d for d in documentos if d.get("tipo") == TipoDoc.COMP_JADLOG
    ]
    if not candidatos:
        return None
    if len(candidatos) == 1:
        return candidatos[0]

    campos_guia = (guia or {}).get("campos", {}) or {}
    numero_titulo = campos_guia.get("numero_guia")

    if numero_titulo:
        por_titulo = [
            d for d in candidatos
            if _mesmo_titulo(
                numero_titulo,
                (d.get("campos", {}) or {}).get("nosso_numero"),
            )
        ]
        if por_titulo:
            if len(por_titulo) > 1:
                log.warning(
                    "Remessa com %d comprovantes do mesmo numero de "
                    "titulo; mantendo o primeiro",
                    len(por_titulo),
                )
            log.info(
                "Comprovante Jadlog escolhido pelo numero do titulo: %s",
                Path(por_titulo[0]["caminho"]).name,
            )
            return por_titulo[0]

    valor_guia = _numero_local(campos_guia.get("valor_guia"))
    if valor_guia is not None:
        por_valor = []
        for d in candidatos:
            v = _numero_local(
                (d.get("campos", {}) or {}).get("valor_pago_jadlog")
            )
            if v is not None and abs(v - valor_guia) <= TOLERANCIA_VALOR:
                por_valor.append(d)
        if por_valor:
            log.info(
                "Comprovante Jadlog escolhido pelo valor %.2f: %s",
                valor_guia,
                Path(por_valor[0]["caminho"]).name,
            )
            return por_valor[0]

    log.warning(
        "Remessa com %d comprovantes Jadlog e nenhum casa com a guia "
        "(titulo %s, valor %s). Mantendo o primeiro: %s",
        len(candidatos),
        numero_titulo or "-",
        ("%.2f" % valor_guia) if valor_guia is not None else "-",
        Path(candidatos[0]["caminho"]).name,
    )
    return candidatos[0]


def _avisar_guias_conflitantes(remessa, documentos):
    """Avisa no log quando a pasta tem guias de valores diferentes.

    Uma pasta de remessa deve conter UM conjunto documental. Quando
    aparecem duas guias com valores diferentes, uma delas pertence a
    outra remessa - sintoma de importacao misturada, nao de leitura.
    """
    guias = [d for d in documentos if d.get("tipo") == TipoDoc.GUIA]
    if len(guias) < 2:
        return
    valores = set()
    for g in guias:
        v = _numero_local((g.get("campos", {}) or {}).get("valor_guia"))
        if v is not None:
            valores.add(round(v, 2))
    if len(valores) > 1:
        log.warning(
            "Remessa %s: %d guias com valores diferentes na mesma pasta "
            "(%s). Provavel mistura de remessas na importacao.",
            remessa,
            len(guias),
            ", ".join("%.2f" % v for v in sorted(valores)),
        )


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
    print("TESTE (nao grava nada no banco)")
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

    # 1) numero do titulo decide, mesmo com o errado vindo antes
    guia = doc("g/guia.pdf", TipoDoc.GUIA,
               {"numero_guia": "00026380982", "valor_guia": 220.70})
    errado = doc("g/MARCOS EVANGELISTA2.pdf", TipoDoc.COMP_JADLOG,
                 {"nosso_numero": "00099999999", "valor_pago_jadlog": 719.77})
    certo = doc("g/MARCOS EVANGELISTA4.pdf", TipoDoc.COMP_JADLOG,
                {"nosso_numero": "026380982-3", "valor_pago_jadlog": 220.70})
    total += 1
    esc = mod._escolher_comprovante_jadlog([guia, errado, certo], guia)
    if esc is certo:
        ok += 1
        print("  1. numero do titulo escolhe o certo        OK")
    else:
        print("  1. numero do titulo escolhe o certo        FALHOU (%s)"
              % (esc or {}).get("caminho"))

    # 2) sem numero_guia, o valor decide
    guia2 = doc("h/guia.pdf", TipoDoc.GUIA, {"valor_guia": 36.10})
    c1 = doc("h/a.pdf", TipoDoc.COMP_JADLOG,
             {"nosso_numero": "1111111", "valor_pago_jadlog": 18.92})
    c2 = doc("h/b.pdf", TipoDoc.COMP_JADLOG,
             {"nosso_numero": "2222222", "valor_pago_jadlog": 36.10})
    total += 1
    esc2 = mod._escolher_comprovante_jadlog([guia2, c1, c2], guia2)
    if esc2 is c2:
        ok += 1
        print("  2. sem numero, o valor escolhe o certo     OK")
    else:
        print("  2. sem numero, o valor escolhe o certo     FALHOU (%s)"
              % (esc2 or {}).get("caminho"))

    # 3) um candidato so: devolve ele
    guia3 = doc("i/guia.pdf", TipoDoc.GUIA, {"valor_guia": 10.0})
    unico = doc("i/u.pdf", TipoDoc.COMP_JADLOG,
                {"nosso_numero": "3333333", "valor_pago_jadlog": 99.99})
    total += 1
    if mod._escolher_comprovante_jadlog([guia3, unico], guia3) is unico:
        ok += 1
        print("  3. candidato unico e devolvido            OK")
    else:
        print("  3. candidato unico e devolvido            FALHOU")

    # 4) nenhum casa: cai no primeiro, sem estourar
    guia4 = doc("j/guia.pdf", TipoDoc.GUIA, {"valor_guia": 10.0})
    a = doc("j/a.pdf", TipoDoc.COMP_JADLOG,
            {"nosso_numero": "4444444", "valor_pago_jadlog": 55.0})
    b = doc("j/b.pdf", TipoDoc.COMP_JADLOG,
            {"nosso_numero": "5555555", "valor_pago_jadlog": 66.0})
    total += 1
    if mod._escolher_comprovante_jadlog([guia4, a, b], guia4) is a:
        ok += 1
        print("  4. sem match cai no primeiro              OK")
    else:
        print("  4. sem match cai no primeiro              FALHOU")

    # 5) o aviso de guias conflitantes nao pode estourar
    total += 1
    try:
        mod._avisar_guias_conflitantes(
            "TESTE",
            [
                doc("k/g1.pdf", TipoDoc.GUIA, {"valor_guia": 10.0}),
                doc("k/g2.pdf", TipoDoc.GUIA, {"valor_guia": 20.0}),
            ],
        )
        mod._avisar_guias_conflitantes("TESTE", [])
        ok += 1
        print("  5. aviso de guias conflitantes            OK")
    except Exception as e:
        print("  5. aviso de guias conflitantes            FALHOU: %s" % e)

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

    if "def _escolher_comprovante_jadlog(" in t:
        feitos.append(("1. funcoes auxiliares", "ja aplicado"))
    elif t.count(ANCORA_MONTAR) == 1:
        t = t.replace(ANCORA_MONTAR, HELPER + ANCORA_MONTAR, 1)
        feitos.append(("1. funcoes auxiliares", "aplicado"))
    else:
        feitos.append(
            ("1. funcoes auxiliares",
             "ANCORA NAO ENCONTRADA (%d)" % t.count(ANCORA_MONTAR))
        )

    t = troca(t, BLOCO_VELHO, BLOCO_NOVO,
              "2. escolha do comprovante", feitos)

    print("=" * 70)
    for rotulo, estado in feitos:
        print("  %-32s %s" % (rotulo, estado))
    print("=" * 70)

    if any("NAO ENCONTRADA" in e for _, e in feitos):
        print("\nnada foi gravado. Rode este comando e cole a saida:")
        print('  Select-String -Path pipeline.py -Pattern "COMP_JADLOG" '
              "-Context 2,2")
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
