"""Dashboard de acompanhamento no terminal.

Mostra o panorama atual: quantos reembolsos em cada status, quais estão
vencendo, quais precisam de revisão e o tempo médio de reembolso.

CNPJ É SOMENTE LEITURA
O CNPJ da guia e o do comprovante são extraídos e exibidos na planilha,
mas NÃO entram na lista de divergências e NÃO contam como problema. A
seção de divergências filtra apenas por status crítico.

Os contadores de CNPJ continuam aparecendo nos indicadores, mas com o
rótulo "(informativo)" — para o usuário não confundir informação de
leitura com pendência real.

O QUE MUDOU NESTA VERSÃO (v2)
1. CNPJ SAIU DAS DIVERGÊNCIAS
A seção 4 filtrava por "status crítico OU cnpj_divergente". Agora filtra
só por status crítico. A marca "CNPJ" na linha também saiu.
2. DIV_CNPJ SAIU DOS STATUS CRÍTICOS
O motor não gera mais esse status. Mantê-lo na lista não quebrava nada,
mas confundia a leitura.
3. INDICADORES COM RÓTULO INFORMATIVO
"CNPJ divergente" e "CNPJ não lido" agora dizem "(informativo)".
4. NOVA LINHA "REMESSAS EM DIVERGÊNCIA"
Separa o que é problema real do que é informação de leitura.
5. LIMITE DE 25 LINHAS NA SEÇÃO DE DIVERGÊNCIAS
Antes eram 15. Como o filtro ficou mais restrito, cabem mais linhas sem
poluir a tela.

As seis seções:
  1. Panorama por status
  2. Indicadores
  3. Vencimentos nos próximos 7 dias
  4. Divergências para revisão
  5. Remessas incompletas
  6. Últimas 10 movimentações
"""

from datetime import datetime, timedelta

import database as db
import persistence as ps
from config import Status
from log_manager import get_logger

log = get_logger("dashboard")

# Status que contam como divergência real.
# DIV_CNPJ NÃO está aqui: o CNPJ é somente leitura.
STATUS_CRITICOS = {
    Status.DIV_VALOR,
    Status.DIV_NF,
    Status.DIV_DATA,
    Status.REVISAO,
    Status.AGRUPADO,
}

# Quantas linhas mostrar na seção de divergências.
LIMITE_DIVERGENCIAS = 25


def _linha(char="─", n=70):
    print(char * n)


def _titulo(texto):
    print()
    _linha("═")
    print(f"  {texto}")
    _linha("═")


def _barra(qtd: int, total: int, largura: int = 30) -> str:
    """Gera uma barra proporcional em texto."""
    if total == 0:
        return ""
    return "█" * int(round((qtd / total) * largura))


def _e_divergente_cnpj(registro: dict) -> bool:
    """Remessa com CNPJ divergente entre guia e comprovante.

    Informativo. Usado apenas no contador do indicador, nunca no filtro
    da seção de divergências.
    """
    return registro.get("cnpj_divergente") in (True, 1, "True")


def _cnpj_nao_lido(registro: dict) -> bool:
    """Remessa onde o CNPJ nao foi extraido em um dos documentos."""
    valor = registro.get("cnpj_divergente")
    return valor is None or valor == ""


def _formatar_reais(valor) -> str:
    """Formata um valor em reais. Devolve travessão quando vazio."""
    if valor is None or valor == "":
        return "—"
    try:
        return (
            f"R$ {float(valor):,.2f}".replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )
    except (TypeError, ValueError):
        return str(valor)


def mostrar_dashboard():
    """Exibe o dashboard completo no terminal."""
    registros = db.listar()
    if not registros:
        _titulo("DASHBOARD")
        print("\n  Nenhum reembolso no banco ainda.")
        return

    total = len(registros)

    # ------------------------------------------------------------------
    # 1. PANORAMA POR STATUS
    # ------------------------------------------------------------------
    _titulo("PANORAMA POR STATUS")

    por_status = ps.estatisticas_por_status()
    print()
    for status, qtd in sorted(por_status.items(), key=lambda x: -x[1]):
        pct = (qtd / total) * 100
        print(f"  {status:<28} {qtd:>4}  {pct:>5.1f}%  {_barra(qtd, total)}")

    # ------------------------------------------------------------------
    # 2. INDICADORES
    # ------------------------------------------------------------------
    _titulo("INDICADORES")

    conferidos = por_status.get(Status.CONFERIDO, 0)
    incompletas = por_status.get(Status.INCOMPLETA, 0)
    criticos = sum(por_status.get(s, 0) for s in STATUS_CRITICOS)
    aguardando = por_status.get(Status.AGUARDANDO, 0)

    div_cnpj = sum(1 for r in registros if _e_divergente_cnpj(r))
    nao_lido = sum(1 for r in registros if _cnpj_nao_lido(r))

    print(f"\n  Total de reembolsos:       {total}")
    print(
        f"  Conferidos:                {conferidos} ({conferidos / total * 100:.1f}%)"
    )
    print(
        f"  Incompletas:               {incompletas} ({incompletas / total * 100:.1f}%)"
    )
    print(f"  Em divergência:            {criticos} ({criticos / total * 100:.1f}%)")
    print(f"  Aguardando comprovante:    {aguardando}")

    # CNPJ: informação de leitura, não pendência
    print(f"  CNPJ divergente (informativo):  {div_cnpj}")
    print(f"  CNPJ não lido (informativo):    {nao_lido}")

    # "is not None": zero e um valor legitimo (reembolso no mesmo dia).
    # Com "if r.get(...)" o zero era descartado e ficava fora da media.
    dias = [r["dias_reembolso"] for r in registros
            if r.get("dias_reembolso") is not None]
    if dias:
        print(f"  Tempo médio de reembolso:  {sum(dias) / len(dias):.1f} dias")

    if incompletas:
        print(
            "\n  As incompletas têm campo não lido. "
            "Use a opção 9 (revisão) ou a tela Revisar para corrigir."
        )

    # ------------------------------------------------------------------
    # 3. VENCIMENTOS PRÓXIMOS
    # ------------------------------------------------------------------
    _titulo("VENCIMENTOS NOS PRÓXIMOS 7 DIAS")

    hoje = datetime.now().date()
    limite = hoje + timedelta(days=7)

    vencendo = []
    for r in registros:
        dv = r.get("data_vencimento")
        if not dv:
            continue
        try:
            data = datetime.fromisoformat(str(dv)[:10]).date()
        except (ValueError, TypeError):
            continue
        if hoje <= data <= limite:
            vencendo.append((data, r))

    if not vencendo:
        print("\n  Nenhum vencimento nos próximos 7 dias.")
    else:
        vencendo.sort(key=lambda x: x[0])
        for data, r in vencendo:
            dias_restantes = (data - hoje).days
            alerta = "!" if dias_restantes <= 2 else " "
            print(
                f"  {alerta} {data.strftime('%d/%m')} ({dias_restantes}d) — "
                f"{r['numero_remessa']} — {r.get('cliente') or 'sem cliente'} — "
                f"{_formatar_reais(r.get('valor_guia'))}"
            )

    # ------------------------------------------------------------------
    # 4. DIVERGÊNCIAS PARA REVISÃO
    # Filtra APENAS por status crítico. O CNPJ não entra aqui: ele é
    # somente leitura e aparece na planilha como coluna informativa.
    # ------------------------------------------------------------------
    _titulo("DIVERGÊNCIAS PARA REVISÃO")

    divergentes = [r for r in registros if r.get("status") in STATUS_CRITICOS]

    if not divergentes:
        print("\n  Nenhuma divergência pendente.")
    else:
        divergentes.sort(key=lambda r: r.get("valor_guia") or 0, reverse=True)
        print()
        for r in divergentes[:LIMITE_DIVERGENCIAS]:
            print(
                f"  {r['numero_remessa']:<18} {r['status']:<20} "
                f"{_formatar_reais(r.get('valor_guia')):>14}  "
                f"{(r.get('cliente') or 'sem cliente'):<28}"
            )
        if len(divergentes) > LIMITE_DIVERGENCIAS:
            print(f"  ... e mais {len(divergentes) - LIMITE_DIVERGENCIAS} divergências")

    # ------------------------------------------------------------------
    # 5. REMESSAS INCOMPLETAS
    # Lista o que falta ler, para o usuário saber por onde começar antes
    # de abrir a tela de revisão.
    # ------------------------------------------------------------------
    if incompletas:
        _titulo("REMESSAS INCOMPLETAS")

        lista = [r for r in registros if r.get("status") == Status.INCOMPLETA]
        lista.sort(key=lambda r: r.get("data_atualizacao") or "", reverse=True)

        print()
        for r in lista[:15]:
            motivo = (r.get("motivo_incompleta") or "sem detalhe")[:60]
            formato = r.get("formato_guia") or "—"
            print(
                f"  {r['numero_remessa']:<18} {formato:<10} "
                f"{(r.get('cliente') or 'sem cliente'):<26} {motivo}"
            )
        if len(lista) > 15:
            print(f"  ... e mais {len(lista) - 15} incompletas")

    # ------------------------------------------------------------------
    # 6. ÚLTIMAS MOVIMENTAÇÕES
    # ------------------------------------------------------------------
    _titulo("ÚLTIMAS 10 MOVIMENTAÇÕES")

    print()
    for h in ps.historico_recente(10):
        print(
            f"  {h['criado_em'][:16]} | {h['numero_remessa']:<16} | "
            f"{h['status_anterior'] or '—':<22} -> {h['status_novo']}"
        )

    print()
