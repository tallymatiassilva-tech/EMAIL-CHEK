"""Corrige a guia da 18249200595902 (os R$ 11,97 do lote 1).

DIAGNOSTICO
    A pasta tem duas guias do MESMO cliente (cnpj 04200198000108):
        JOSE RAILSON ARAUJO DO NASCIMENTO1.pdf   37.24
        KAUA LAYON DA SILVA GOMES1.pdf           25.27
    O lote declara 25.27 (planilha junto.xlsx) e o pipeline leu 37.24.
    A diferenca e exatamente os R$ 11,97 da soma.

    Nao e contaminacao de outro contribuinte: as duas guias sao do
    Marlon. Por isso checar CNPJ nao resolveria - e mistura entre
    remessas do mesmo cliente.

GUARDAS
    1. So aplica se houver EXATAMENTE UMA guia com o valor declarado.
       Zero ou duas -> nao grava nada.
    2. Confere quais colunas existem antes do UPDATE.
    3. valor_pago_jadlog so muda se houver comprovante Jadlog com o
       mesmo valor da guia. Se nao houver, avisa e mantem o atual,
       a menos que --limpar-pago seja usado.
    4. Copia o banco antes de gravar.

USO
    python corrigir_guia_595902.py                       # mostra
    python corrigir_guia_595902.py --aplicar             # grava
    python corrigir_guia_595902.py --aplicar --limpar-pago
"""
import argparse
import hashlib
import re
import shutil
from datetime import datetime
from pathlib import Path

import database as db

REMESSA = "18249200595902"
LOTE = 1
TOL = 0.02
MOTIVO = (
    "Guia corrigida manualmente em 04/12/2026: a pasta tinha duas guias do "
    "mesmo cliente (37,24 e 25,27). O lote declara 25,27; o pipeline havia "
    "lido 37,24. Diferenca de 11,97 na soma das guias do lote."
)


def f(v):
    try:
        return "%.2f" % float(v)
    except (TypeError, ValueError):
        return "-"


def dig(v):
    return re.sub(r"\D", "", str(v or ""))


def caminho_banco():
    for mod_nome in ("config", "database"):
        try:
            mod = __import__(mod_nome)
        except Exception:
            continue
        for attr in ("CAMINHO_BANCO", "BANCO", "DB_PATH", "ARQUIVO_BANCO",
                     "CAMINHO_DB"):
            v = getattr(mod, attr, None)
            if isinstance(v, (str, Path)) and str(v):
                p = Path(v)
                if p.is_file():
                    return p
    for p in (Path("data/reembolsos.db"), Path("reembolsos.db")):
        if p.is_file():
            return p
    return None


def colunas(tabela="reembolsos"):
    with db.cursor() as cur:
        cur.execute("PRAGMA table_info(%s)" % tabela)
        return {r["name"] for r in cur.fetchall()}


def estado():
    with db.cursor() as cur:
        cur.execute("SELECT * FROM reembolsos WHERE numero_remessa = ?", (REMESSA,))
        linha = cur.fetchone()
        reg = dict(linha) if linha else None
        cur.execute(
            "SELECT valor_declarado FROM lote_remessas "
            "WHERE lote_id = ? AND numero_remessa = ?", (LOTE, REMESSA))
        vb = cur.fetchone()
        cur.execute(
            "SELECT COUNT(*) AS n FROM lote_remessas WHERE lote_id = ?", (LOTE,))
        qtd = cur.fetchone()["n"]
    return reg, (dict(vb) if vb else None), qtd


def ler_pasta():
    """Guias e comprovantes distintos, por assinatura de conteudo.

    Deduplica por (cnpj, numero_guia, valor, vencimento) e nao por hash:
    o mesmo PDF salvo duas vezes gera hashes diferentes, mas os dados
    impressos sao os mesmos. Ja duas guias diferentes com o mesmo valor
    continuam sendo dois documentos - e isso importa.
    """
    try:
        import pdf_reader
        from config import PASTA_ANEXOS_PADRAO, TipoDoc
        from document_classifier import classificar
    except Exception as e:
        raise SystemExit("modulos de leitura indisponiveis: %s" % e)

    pasta = Path(PASTA_ANEXOS_PADRAO) / REMESSA
    if not pasta.is_dir():
        return None, [], []

    guias, comps = [], []
    vistos_g, vistos_c = set(), set()

    for arq in sorted(pasta.iterdir()):
        if not arq.is_file() or arq.suffix.lower() != ".pdf":
            continue
        try:
            tipo, _ = classificar(arq)
        except Exception:
            continue
        try:
            if tipo == TipoDoc.GUIA:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.GUIA)
                v = d.get("valor_guia")
                if not v:
                    continue
                assinatura = (dig(d.get("cnpj")), str(d.get("numero_guia") or ""),
                              round(float(v), 2), str(d.get("data_vencimento") or ""))
                if assinatura in vistos_g:
                    continue
                vistos_g.add(assinatura)
                guias.append({"arq": arq, "valor": float(v),
                              "cnpj": assinatura[0],
                              "numero_guia": d.get("numero_guia")})
            elif tipo == TipoDoc.COMP_JADLOG:
                d = pdf_reader.extrair_por_tipo(arq, TipoDoc.COMP_JADLOG)
                v = d.get("valor_pago_jadlog")
                if not v:
                    continue
                assinatura = (round(float(v), 2), str(d.get("nosso_numero") or ""),
                              str(d.get("autenticacao") or ""))
                if assinatura in vistos_c:
                    continue
                vistos_c.add(assinatura)
                comps.append({"arq": arq, "valor": float(v)})
        except Exception:
            continue
    return pasta, guias, comps


def somar_lote():
    with db.cursor() as cur:
        cur.execute(
            "SELECT SUM(l.valor_declarado) AS vd, SUM(r.valor_guia) AS vg, "
            "SUM(r.valor_pago_jadlog) AS vp FROM lote_remessas l "
            "JOIN reembolsos r ON r.numero_remessa = l.numero_remessa "
            "WHERE l.lote_id = ?", (LOTE,))
        return dict(cur.fetchone())


def aplicar(guia, comp, limpar_pago):
    bk = caminho_banco()
    if bk:
        alvo = bk.with_name("%s_antes_guia_%s%s"
                            % (bk.stem,
                               datetime.now().strftime("%Y%m%d_%H%M%S"),
                               bk.suffix))
        shutil.copy2(bk, alvo)
        print("backup do banco:", alvo.name)
    else:
        print("AVISO: nao localizei o arquivo do banco para backup")

    campos = {
        "valor_guia": guia["valor"],
        "caminho_guia": str(guia["arq"]),
        "motivo_incompleta": MOTIVO,
        "data_atualizacao": datetime.now().isoformat(timespec="seconds"),
    }
    if comp:
        campos["valor_pago_jadlog"] = comp["valor"]
        campos["caminho_comp_jadlog"] = str(comp["arq"])
        print("comprovante ajustado: %s (%.2f)" % (comp["arq"].name, comp["valor"]))
    elif limpar_pago:
        campos["valor_pago_jadlog"] = None
        print("valor_pago_jadlog zerado (sem comprovante que case)")

    existentes = colunas()
    faltando = [k for k in campos if k not in existentes]
    if faltando:
        print("AVISO: coluna(s) inexistente(s), ignorando:", faltando)
        campos = {k: v for k, v in campos.items() if k in existentes}
    if not campos:
        raise SystemExit("nada a gravar: nenhuma coluna valida")

    with db.cursor() as cur:
        cur.execute(
            "UPDATE reembolsos SET %s WHERE numero_remessa = ?"
            % ", ".join("%s = ?" % k for k in campos),
            list(campos.values()) + [REMESSA])
    print("gravado: valor_guia %.2f | %s" % (guia["valor"], guia["arq"].name))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--limpar-pago", action="store_true",
                    help="zera valor_pago_jadlog quando nenhum comprovante casa")
    a = ap.parse_args()

    reg, vinc, qtd = estado()
    if not reg:
        raise SystemExit("remessa %s nao encontrada no banco" % REMESSA)

    print("=" * 76)
    print("1. HOJE NO BANCO")
    print("=" * 76)
    for k in ("status", "valor_guia", "valor_pago_jadlog", "cliente"):
        print("  %-20s %r" % (k, reg.get(k)))
    for k in ("caminho_guia", "caminho_comp_jadlog"):
        v = reg.get(k) or ""
        print("  %-20s %s" % (k, ("..." + v[-52:]) if len(v) > 52 else (v or "-")))
    declarado = (vinc or {}).get("valor_declarado")
    print("  %-20s %r" % ("declarado no lote", declarado))

    pasta, guias, comps = ler_pasta()
    print()
    print("=" * 76)
    print("2. DOCUMENTOS DISTINTOS NA PASTA")
    print("=" * 76)
    if pasta is None:
        raise SystemExit("pasta nao encontrada: %s" % REMESSA)
    for g in guias:
        print("  GUIA      %-40s %8s  cnpj %s  num %s"
              % (g["arq"].name[:40], f(g["valor"]), g["cnpj"] or "-",
                 g["numero_guia"] or "-"))
    for c in comps:
        print("  COMP JAD  %-40s %8s" % (c["arq"].name[:40], f(c["valor"])))

    print()
    print("=" * 76)
    print("3. QUAL DOCUMENTO BATE O DECLARADO")
    print("=" * 76)
    if declarado is None:
        raise SystemExit("sem valor_declarado em lote_remessas - alvo indefinido")
    alvo = float(declarado)
    print("  alvo: %.2f" % alvo)

    casam = [g for g in guias if abs(g["valor"] - alvo) <= TOL]
    if len(casam) != 1:
        print("  %d guia(s) casam o valor declarado." % len(casam))
        if len(casam) == 0:
            print("  Nada sera gravado: nenhuma guia corresponde ao declarado.")
        else:
            print("  Nada sera gravado: ha mais de uma candidata.")
            for g in casam:
                print("     %s (%.2f) num %s"
                      % (g["arq"].name, g["valor"], g["numero_guia"] or "-"))
        raise SystemExit(1)

    guia = casam[0]
    comp = next((c for c in comps if abs(c["valor"] - alvo) <= TOL), None)
    print("  guia eleita      : %s (%.2f)" % (guia["arq"].name, guia["valor"]))
    print("  comprovante      :",
          ("%s (%.2f)" % (comp["arq"].name, comp["valor"])) if comp
          else "NENHUM com esse valor na pasta")

    atual_g = reg.get("valor_guia")
    atual_p = reg.get("valor_pago_jadlog")
    ja_certo = (atual_g is not None and abs(float(atual_g) - alvo) <= TOL)
    if ja_certo:
        print()
        print("  valor_guia ja esta correto - nada a fazer")
        print("  valor_pago_jadlog atual:", f(atual_p))
        return
    if not comp and atual_p is not None:
        print()
        print("  ATENCAO: valor_pago_jadlog hoje e %.2f, mas nao ha comprovante"
              % float(atual_p))
        print("  com %.2f na pasta. Esse pagamento provavelmente veio do" % alvo)
        print("  documento errado. Use --limpar-pago para zerar, ou corrija a mao.")

    print()
    if not a.aplicar:
        print("nada gravado. Rode com --aplicar.")
        return

    print("=" * 76)
    print("APLICANDO")
    print("=" * 76)
    aplicar(guia, comp, a.limpar_pago)

    print()
    print("=" * 76)
    print("4. LOTE %d DEPOIS" % LOTE)
    print("=" * 76)
    s = somar_lote()
    print("  remessas        :", qtd)
    print("  soma declarada  : %.2f" % (s["vd"] or 0))
    print("  soma das guias  : %.2f" % (s["vg"] or 0))
    print("  soma dos pagos  : %.2f" % (s["vp"] or 0))
    fecha = abs(float(s["vg"] or 0) - float(s["vd"] or 0)) <= TOL
    print("  guias = lote?   :", fecha)


if __name__ == "__main__":
    main()
