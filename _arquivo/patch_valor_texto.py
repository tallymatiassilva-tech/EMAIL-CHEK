"""Corrige a aba 2 (Pendencias): valor gravado como texto.

CAUSA
    A remessa 18121605216946 tem 'Valor da guia' em valor_guia e
    'Pago pela Jadlog' em valor_pago_jadlog. Sao rotulos do PDF, nao
    valores. O float() direto levanta ValueError e derruba a aba
    inteira, escondendo as outras 150 remessas em revisao.

CORRECAO
    Helper _num() converte com tolerancia e devolve None quando o texto
    nao e numero. As comparacoes passam a ignorar o campo em vez de
    estourar. Aplicado em _pendencias_de_divergencia e em
    _divergencias_legiveis, que usam a mesma conversao.

USO
    python patch_valor_texto.py            # dry-run
    python patch_valor_texto.py --aplicar  # grava e testa
"""
import importlib
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path

ALVO = Path("pipeline.py")
APLICAR = "--aplicar" in sys.argv

MARCA = "def _pendencias_de_divergencia(registro: dict) -> list[dict]:"

HELPER = '''def _num(v):
    """Converte um valor em float. Devolve None quando nao e numero.

    O banco tem campo numerico com rotulo de PDF gravado dentro
    ('Valor da guia', 'Pago pela Jadlog'). Sem esta tolerancia, o
    float() direto levanta ValueError e derruba a aba de pendencias
    inteira por causa de uma remessa.
    """
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    # aceita 1.234,56 e 1234.56
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


'''

BLOCO_VELHO = (
    '    valor_guia = registro.get("valor_guia")\n'
    '    valor_jadlog = registro.get("valor_pago_jadlog")\n'
    '    valor_cliente = registro.get("valor_reembolso_cliente")\n'
)
BLOCO_NOVO = (
    '    valor_guia = _num(registro.get("valor_guia"))\n'
    '    valor_jadlog = _num(registro.get("valor_pago_jadlog"))\n'
    '    valor_cliente = _num(registro.get("valor_reembolso_cliente"))\n'
)


def troca_todas(t, velho, novo, rotulo, feitos, esperado=None):
    n = t.count(velho)
    if n == 0 and novo in t:
        feitos.append((rotulo, "ja aplicado"))
        return t
    if n == 0:
        feitos.append((rotulo, "ANCORA NAO ENCONTRADA"))
        return t
    if esperado and n != esperado:
        feitos.append((rotulo, "ocorrencias: %d (esperado %d)" % (n, esperado)))
    feitos.append((rotulo, "aplicado em %d ocorrencia(s)" % n))
    return t.replace(velho, novo)


def main():
    if not ALVO.is_file():
        raise SystemExit("arquivo nao encontrado: %s" % ALVO)

    raw = ALVO.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in txt else "\n"
    t = txt.replace("\r\n", "\n")
    feitos = []

    if "def _num(v):" in t:
        feitos.append(("1. helper _num", "ja aplicado"))
    elif t.count(MARCA) == 1:
        t = t.replace(MARCA, HELPER + MARCA, 1)
        feitos.append(("1. helper _num", "aplicado"))
    else:
        feitos.append(("1. helper _num",
                       "ANCORA NAO ENCONTRADA (%d)" % t.count(MARCA)))

    t = troca_todas(t, BLOCO_VELHO, BLOCO_NOVO,
                    "2. conversao tolerante", feitos, esperado=2)

    print("=" * 70)
    for rotulo, estado in feitos:
        print("  %-30s %s" % (rotulo, estado))
    print("=" * 70)

    if any("NAO ENCONTRADA" in e for _, e in feitos):
        print("\nnada foi gravado.")
        return

    proposto = t.replace("\n", nl)
    try:
        compile(proposto, str(ALVO), "exec")
    except SyntaxError as e:
        raise SystemExit("proposta invalida, nada gravado: linha %s: %s"
                         % (e.lineno, e.msg))

    if not APLICAR:
        print("\nSINTAXE OK. Nada foi gravado. Use --aplicar")
        return

    d = Path("_backups") / datetime.now().strftime("%Y%m%d_%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ALVO, d / ALVO.name)
    ALVO.write_bytes((("\ufeff" if bom else "") + proposto).encode("utf-8"))
    print("\ngravado. backup em %s" % d)

    print()
    print("=" * 70)
    print("TESTE")
    print("=" * 70)
    for m in list(sys.modules):
        if m == "pipeline":
            del sys.modules[m]
    try:
        mod = importlib.import_module("pipeline")
    except Exception:
        traceback.print_exc()
        return
    try:
        itens = mod.listar_pendencias()
        print("  listar_pendencias: %d pendencia(s)" % len(itens))
        for r in itens:
            if str(r.get("numero_remessa")) == "18121605216946":
                print("    18121605216946: %s"
                      % (r.get("descricao") or "")[:70])
                break
    except Exception:
        print("  listar_pendencias ainda falha:")
        traceback.print_exc()
        return
    try:
        print("  contar_pendencias: %s" % mod.contar_pendencias())
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    main()
