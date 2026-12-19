"""Patch: grava instituicao e layout do comprovante do cliente. v1

CONTEXTO
    A deteccao foi calibrada contra os 234 comprovantes reais e fechou
    sete ancoras independentes:
        SANTANDER 77 | BANCO_DO_BRASIL 77 | ITAU 17 | MERCADO_PAGO 4
        INTER 4 | CAIXA 3 | SICREDI 3 | VIACREDI 1 | BRADESCO 1
    As colunas instituicao_comprovante e layout_comprovante ja existem no
    banco e os 234 registros foram preenchidos pela migracao.

O QUE FAZ
    1. insere as funcoes de deteccao em pipeline.py, antes de
       _montar_registro
    2. no bloco do comprovante do cliente, grava os dois campos
    3. acrescenta duas colunas em COLUNAS do export_excel.py

POR QUE ASSIM
    upsert_reembolso() filtra as chaves pelas colunas reais (PRAGMA) e
    DESCARTA em silencio o campo que nao tem coluna. Por isso a ordem
    foi: coluna primeiro (migracao), patch depois.

NAO FAZ
    nao altera banco, nao move arquivo, nao reprocessa remessa. So muda
    o codigo. As 234 ja gravadas continuam como estao ate serem
    reprocessadas - e nem precisam ser, a migracao ja preencheu.

USO
    python patch_instituicao.py            # dry-run
    python patch_instituicao.py --aplicar  # grava e testa
"""
import importlib
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path

PIPELINE = Path("pipeline.py")
EXPORT = Path("export_excel.py")
APLICAR = "--aplicar" in sys.argv

ANCORA_MONTAR = (
    "def _montar_registro(remessa: str, documentos: list[dict], "
    "conferencia: dict) -> dict:"
)

BLOCO_CLIENTE_VELHO = (
    '    if comp_cliente:\n'
    '        c = comp_cliente["campos"]\n'
    '        registro["caminho_comp_cliente"] = str(comp_cliente["caminho"])\n'
    '        registro["valor_reembolso_cliente"] = c.get("valor_reembolso")\n'
    '        registro["data_reembolso_cliente"] = c.get("data_reembolso")\n'
    '        registro["cnpj_comprovante"] = c.get("cnpj_pagador")\n'
)
BLOCO_CLIENTE_NOVO = BLOCO_CLIENTE_VELHO + (
    '        # v8 - instituicao e layout do comprovante do CLIENTE.\n'
    '        # Leitura apenas: nao decide status, nao gera pendencia.\n'
    '        registro["instituicao_comprovante"], registro["layout_comprovante"] = (\n'
    '            _instituicao_e_layout(c.get("texto") or "")\n'
    '        )\n'
)

COLUNA_EXPORT_ANCORA = '    ("data_reembolso_cliente", "Data Reembolso", 15),\n'
COLUNA_EXPORT_NOVA = COLUNA_EXPORT_ANCORA + (
    '    ("instituicao_comprovante", "Instituicao", 20),\n'
    '    ("layout_comprovante", "Layout", 14),\n'
)

HELPER = '''# ---------------------------------------------------------------- v8 instituicao
# Instituicao do comprovante de REEMBOLSO DO CLIENTE.
#
# Regra calibrada contra 234 comprovantes reais. Em layouts com os blocos
# "dados do pagador" e "dados do recebedor", o campo "instituicao"
# pertence ao RECEBEDOR - e o recebedor e a Jadlog, que recebe no Banco do
# Brasil. Usar esse campo rotulava 30 clientes de outros bancos como BB.
# Por isso a busca fica restrita ao bloco do pagador.
import re as _re_inst

_INS_MARCA_PAG = ("dados do pagador", "dados de quem esta pagando",
                  "dados de quem está pagando", "quem pagou", "pagador pagador")
_INS_MARCA_REC = ("dados do recebedor", "dados de quem esta recebendo",
                  "dados de quem está recebendo", "dados de quem recebe",
                  "quem recebeu", "recebedor recebedor")
_INS_MARCA_ORG = ("origem e destino",)
_INS_TETO = 520
_INS_JANELA = 40
_INS_FOLGA = 20

# Assinatura do EMISSOR do comprovante = banco do cliente.
_INS_ITAU = (r"4090\\s*1685", r"www\\.itau\\.com\\.br", r"0800\\s*570\\s*0011")

_INS_BANCOS = (
    ("ITAU", (r"4090\\s*1685", r"www\\.itau\\.com\\.br", r"ita[uú]\\s*unibanco",
              r"\\bbco\\s+ita[uú]", r"banco\\s+ita[uú]")),
    ("BANCO_DO_BRASIL", (r"entre\\s+contas\\s+correntes\\s+bb", r"bb\\s*tecnologia",
                         r"banco\\s+do\\s+brasil", r"\\bbco\\s+do\\s+brasil")),
    ("CAIXA", (r"caixa\\s+econ[oô]mica",)),
    ("BRADESCO", (r"bradesco",)),
    ("SANTANDER", (r"santander",)),
    ("NUBANK", (r"nubank", r"nu\\s+pagamentos")),
    ("INTER", (r"banco\\s+inter", r"\\bbco\\s+inter",
               r"3003\\s*4070", r"0800\\s*940\\s*7772")),
    ("C6", (r"\\bc6\\s*bank\\b",)),
    ("PICPAY", (r"picpay",)),
    ("MERCADO_PAGO", (r"mercado\\s+pago",)),
    ("SICOOB", (r"sicoob",)),
    ("SICREDI", (r"sicredi",)),
    ("VIACREDI", (r"viacredi",)),
    ("CRESOL", (r"cresol",)),
    ("UNICRED", (r"unicred",)),
    ("BANRISUL", (r"banrisul",)),
    ("SAFRA", (r"\\bsafra\\b",)),
)

_INS_LAYOUT = (("pix", r"\\bpix\\b"),
               ("entre_contas", r"entre\\s+contas"),
               ("ted", r"\\bted\\b"),
               ("doc", r"\\bdoc\\b"),
               ("transferencia", r"transfer[eê]ncia"))

_INS_FATURA = _re_inst.compile(
    r"invoice\\s+jadlog|n[ºo°]\\s*da\\s*fatura"
    r"|presta[cç][aã]o\\s+de\\s+servi[cç]os\\s+de\\s+transp"
)


def _ins_ancoras(t):
    """Posicoes logo APOS cada marcador, com sobrepostos agrupados.

    O layout da Caixa repete o marcador ("pagador pagador pagador"). Sem
    agrupar, a segunda ocorrencia virava fim do bloco e o bloco nascia
    vazio - foi o que fez CAIXA zerar em versoes anteriores.
    """
    raw = []
    for marca, tipo in ([(m, "pag") for m in _INS_MARCA_PAG]
                        + [(m, "rec") for m in _INS_MARCA_REC]
                        + [(m, "org") for m in _INS_MARCA_ORG]):
        i = 0
        while True:
            p = t.find(marca, i)
            if p < 0:
                break
            raw.append((p, tipo, len(marca)))
            i = p + 1
    if not raw:
        return []
    raw.sort(key=lambda x: x[0])
    out, i = [], 0
    while i < len(raw):
        j = i
        while (j + 1 < len(raw) and raw[j + 1][1] == raw[j][1]
               and raw[j + 1][0] - raw[j][0] <= _INS_JANELA):
            j += 1
        out.append((raw[j][0] + raw[j][2], raw[j][1]))
        i = j + 1
    return sorted(out)


def _ins_bloco(t, tipo):
    """Trecho do bloco pedido, ate a proxima ancora."""
    anc = _ins_ancoras(t)
    alvo = [p for p, k in anc if k == tipo]
    if not alvo:
        return ""
    p = alvo[0]
    fim = next((q for q, _ in anc if q > p + _INS_FOLGA), len(t))
    return t[p:min(fim, p + _INS_TETO)]


def _ins_bancos(texto):
    """Bancos presentes, com a posicao do primeiro match de cada um."""
    achados = []
    for nome, pats in _INS_BANCOS:
        for pat in pats:
            m = _re_inst.search(pat, texto)
            if m:
                achados.append((nome, m.start()))
                break
    return sorted(achados, key=lambda x: x[1])


def _ins_por_rotulo(texto):
    """Banco declarado logo depois da palavra 'instituicao'.

    E o campo do banco do pagador quando o documento o nomeia.
    """
    m = _re_inst.search(r"institui[cç][aã]o", texto)
    if not m:
        return None
    achados = _ins_bancos(texto[m.end():])
    if not achados or achados[0][1] > 80:
        return None
    return achados[0][0]


def _ins_detectar(t):
    """Instituicao do BANCO DO CLIENTE, ou None."""
    # 1. emissor do comprovante: assinatura exclusiva do Itau
    for pat in _INS_ITAU:
        if _re_inst.search(pat, t):
            return "ITAU"

    pag = _ins_bloco(t, "pag")
    if pag:
        nome = _ins_por_rotulo(pag)
        if nome:
            return nome
        achados = _ins_bancos(pag)
        if achados:
            return achados[0][0]

    org = _ins_bloco(t, "org")
    if org:
        nome = _ins_por_rotulo(org)
        if nome:
            return nome
        achados = _ins_bancos(org)
        if achados:
            return achados[0][0]

    if _re_inst.search(r"entre\\s+contas\\s+correntes\\s+bb", t):
        return "BANCO_DO_BRASIL"

    rodape = _ins_bancos(t[-420:])
    if len(rodape) == 1:
        return rodape[0][0]

    rec = _ins_bloco(t, "rec")
    resto = t.replace(rec, " ") if rec else t
    if pag:
        resto = resto.replace(pag, " ")
    achados = _ins_bancos(resto)
    if achados:
        return achados[0][0]

    cabecalho = _ins_bancos(t[:220])
    if len(cabecalho) == 1:
        return cabecalho[0][0]

    if _re_inst.search(r"via\\s+sispag", t):
        return "BANCO_DO_BRASIL"
    return None


def _instituicao_e_layout(texto):
    """(instituicao, layout) do comprovante do cliente.

    Leitura apenas. Nao decide status, nao gera pendencia, nao bloqueia
    remessa. Serve para a planilha mostrar de qual banco o cliente pagou.
    """
    t = _re_inst.sub(r"\\s+", " ", (texto or "")).strip().lower()

    if len(t) < 40:
        # Sem texto: comprovante escaneado. Nao e falha de leitura, e PDF
        # sem camada de texto.
        return "NAO INFORMADO - ESCANEADO", "indefinido"

    if _INS_FATURA.search(t):
        # Fatura emitida pela Jadlog nao e comprovante de pagamento.
        return "FATURA DA JADLOG", "fatura"

    instituicao = _ins_detectar(t) or "NAO INFORMADO"

    layout = "indefinido"
    for nome, pat in _INS_LAYOUT:
        if _re_inst.search(pat, t):
            layout = nome
            break
    return instituicao, layout


'''


def troca(t, velho, novo, rotulo, feitos):
    n = t.count(velho)
    if n == 1:
        feitos.append((rotulo, "aplicado"))
        return t.replace(velho, novo, 1)
    if n == 0 and novo.strip() and novo.split("\n")[1] in t:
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

    f = mod._instituicao_e_layout
    casos = [
        ("santander pelo bloco do pagador",
         "comprovante dados do pagador nome fulano cpf 123 "
         "instituicao bco santander (brasil) s.a. dados do recebedor "
         "nome jadlog instituicao banco do brasil s.a.", "SANTANDER"),
        ("itau pela assinatura do emissor",
         "comprovante de transferencia dados de quem esta pagando nome lumar "
         "on line agencia e conta 1601/34237-9 dados de quem esta recebendo "
         "nome jadlog instituicao bco do brasil s.a. contate seu gerente ou "
         "a central no 40901685 www.itau.com.br", "ITAU"),
        ("caixa com marcador repetido",
         "recebedor recebedor recebedor nome jadlog cnpj 04 instituicao banco "
         "do brasil s.a. pagador pagador pagador pagador nome armarinho beira "
         "rio ltda me instituicao caixa economica federal dados da transacao",
         "CAIXA"),
        ("mercado pago por origem e destino",
         "comprovante de pix origem e destino harmonyvino comercio e "
         "distribuicao ltda .- mercado pago cnpj 65.456.488/0001-01 jadlog "
         "logistica s.a banco do brasil s.a. cnpj 04.884.082/0001-35",
         "MERCADO_PAGO"),
        ("entre contas bb",
         "comprovante entre contas correntes bb transacao efetuada com "
         "sucesso valor 760,02 data 26/11/2026", "BANCO_DO_BRASIL"),
        ("via sispag sem banco nomeado",
         "comprovante de transferencia dados do pagador nome uaubox agencia "
         "conta 2976 dados do recebedor nome jadlog chave faturamento "
         "transacao efetuada via sispag 2 de 2", "BANCO_DO_BRASIL"),
        ("inter pela central",
         "comprovante de transferencia dados do pagador nome fulano fale com "
         "a gente capitais e regioes metropolitanas 3003 4070 demais "
         "localidades 0800 940 0007", "INTER"),
    ]
    ok = 0
    for rotulo, texto, esperado in casos:
        obtido = f(texto)[0]
        passou = obtido == esperado
        ok += 1 if passou else 0
        print("  %-42s %s%s" % (rotulo, "OK" if passou else "FALHOU",
                                "" if passou else " (%s)" % obtido))

    total = len(casos) + 2
    inst, lay = f("")
    ok += 1 if (inst, lay) == ("NAO INFORMADO - ESCANEADO", "indefinido") else 0
    print("  %-42s %s" % ("texto vazio vira escaneado",
                          "OK" if inst.startswith("NAO INFORMADO") else "FALHOU"))

    inst, lay = f("invoice jadlog logistica s.a. data 04/08/2026 cnpj "
                  "04.884.082/0001-35 n da fatura 01202903 prestacao de "
                  "servicos de transp 124,56")
    ok2 = (inst, lay) == ("FATURA DA JADLOG", "fatura")
    ok += 1 if ok2 else 0
    print("  %-42s %s" % ("fatura nao e comprovante", "OK" if ok2 else "FALHOU"))

    print("-" * 70)
    print("  %d de %d teste(s) passaram" % (ok, total))
    if ok < total:
        print("  o patch foi gravado, mas a logica nao se comportou como")
        print("  esperado. Nao reprocesse nada antes de conferir.")


def main():
    for alvo in (PIPELINE, EXPORT):
        if not alvo.is_file():
            raise SystemExit("arquivo nao encontrado: %s" % alvo)

    feitos = []

    # ---- pipeline.py
    raw = PIPELINE.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in txt else "\n"
    t = txt.replace("\r\n", "\n")

    if "def _instituicao_e_layout(" in t:
        feitos.append(("1. funcoes de deteccao", "ja aplicado"))
    elif t.count(ANCORA_MONTAR) == 1:
        t = t.replace(ANCORA_MONTAR, HELPER + ANCORA_MONTAR, 1)
        feitos.append(("1. funcoes de deteccao", "aplicado"))
    else:
        feitos.append(("1. funcoes de deteccao",
                       "ANCORA NAO ENCONTRADA (%d)" % t.count(ANCORA_MONTAR)))

    t = troca(t, BLOCO_CLIENTE_VELHO, BLOCO_CLIENTE_NOVO,
              "2. gravacao no registro", feitos)

    # ---- export_excel.py
    raw2 = EXPORT.read_bytes()
    bom2 = raw2.startswith(b"\xef\xbb\xbf")
    txt2 = raw2.decode("utf-8-sig")
    nl2 = "\r\n" if "\r\n" in txt2 else "\n"
    t2 = txt2.replace("\r\n", "\n")

    if '"instituicao_comprovante", "Instituicao"' in t2:
        feitos.append(("3. colunas no export", "ja aplicado"))
    elif t2.count(COLUNA_EXPORT_ANCORA) == 1:
        t2 = t2.replace(COLUNA_EXPORT_ANCORA, COLUNA_EXPORT_NOVA, 1)
        feitos.append(("3. colunas no export", "aplicado"))
    else:
        feitos.append(("3. colunas no export",
                       "ANCORA NAO ENCONTRADA (%d)" % t2.count(COLUNA_EXPORT_ANCORA)))

    print("=" * 70)
    for rotulo, estado in feitos:
        print("  %-32s %s" % (rotulo, estado))
    print("=" * 70)

    if any("NAO ENCONTRADA" in e for _, e in feitos):
        print("\nnada foi gravado. Rode este comando e cole a saida:")
        print('  Select-String -Path pipeline.py -Pattern "BLOCO_CLIENTE|caminho_comp_cliente" -Context 1,3')
        return

    for conteudo, alvo in ((t, PIPELINE), (t2, EXPORT)):
        try:
            compile(conteudo, str(alvo), "exec")
        except SyntaxError as e:
            raise SystemExit(
                "proposta invalida para %s, nada gravado: linha %s: %s"
                % (alvo.name, e.lineno, e.msg)
            )

    if not APLICAR:
        print("\nSINTAXE OK nos dois arquivos. Nada foi gravado. Use --aplicar")
        return

    d = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    for alvo, conteudo, tem_bom in ((PIPELINE, t, bom), (EXPORT, t2, bom2)):
        shutil.copy2(alvo, d / alvo.name)
        alvo.write_bytes((("\ufeff" if tem_bom else "")
                          + conteudo.replace("\n", nl if alvo is PIPELINE else nl2)
                          ).encode("utf-8"))
    print("\ngravado. backup em %s" % d)

    testar()


if __name__ == "__main__":
    main()
