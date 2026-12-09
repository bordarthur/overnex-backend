"""Seção Compras da Visão geral (módulo Distribuidora, padrão visual M3.8: `vgx-par`).

Um resumo do painel Compras (app/telas/paineis/compras.py), com a mesma leitura e as mesmas
regras, no horizonte padrão do painel e sem simular faturamento. Nenhuma regra nova.

Só vem com alguma unidade do setor Distribuidora somada (com unidades de outros setores, conta
só as da Distribuidora: `escopo` "Conta só a Distribuidora"), com a fonte de compras e com a
mediana mensal calculada (o mesmo mínimo de meses do painel). Sem isso, a seção não vem.

- a régua das compras do mês é a mediana mensal dos meses fechados (até 12), como no painel:
  não há orçamento de compras. Quando houver, ele entra no lugar da mediana (no `orcado` do
  bloco e no `curto` do kpi), sem mudar o contrato;
- projeção do mês corrente: o comprado até a data + a mediana × (dias corridos que faltam ÷
  dias do mês);
- os produtos mais urgentes da sugestão: os zerados primeiro, depois os de menos dias de
  venda; crítico o zerado ou abaixo de metade do mínimo, atenção o abaixo do mínimo.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.seguranca.acesso import ContextoConsolidado
from app.seguranca.setores import DISTRIBUIDORA, rotulo_escopo_secao
from app.telas.calendario import mes_parcial, ultimo_dia_do_mes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.paineis import compras
from app.telas.paineis.formato import CEM, brl, dia_mes, mes_ano, nome_mes, plural, q
from app.telas.regras_m38 import arredondado
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import (
    BlocoComprasMes,
    BlocoPar,
    BlocoSugestao,
    CartaoVgxPar,
    KpiVg,
    LegendaComprasMes,
    LinhaSugestaoVgx,
    NomesTendencia,
    ResumoSugestaoVgx,
    Secao,
    Tendencia,
    Valor,
)
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import SecaoDoMes

ZERO = Decimal(0)
MENOS = "−"
# meses fechados no gráfico, antes do corrente
MESES_GRAFICO = 5
URGENTES = 4
TELA = "compras"


def _pct_sinal(d: Decimal) -> str:
    """+27%, −52% (inteiro); zero: "na mediana"."""
    v = arredondado(d, 0)
    if v == 0:
        return "na mediana"
    return (MENOS if v < 0 else "+") + numero(abs(v)) + "%"


def _dias(v: Decimal) -> str:
    return "1 dia" if arredondado(v, 0) == 1 else f"{numero(v)} dias"


def _status_linha(s: compras.Sugestao) -> Status:
    if s.zerado or s.cobertura < s.dias_minimo / 2:
        return "critico"
    return "atencao" if s.abaixo else "saudavel"


def _motivo(s: compras.Sugestao) -> str:
    if s.zerado:
        return "Zerado"
    return "Abaixo do mínimo" if s.abaixo else "Acima do mínimo"


def _quantidade(d: compras.DadosCompras, s: compras.Sugestao) -> str:
    if (kg := s.quilos) is not None:
        return f"{numero(kg)} kg"
    custo = d.custo_unitario.get(s.p.codigo)
    return numero(s.valor / custo) if custo and custo > 0 else "–"


# ---------- kpis ----------


def kpis(
    d: compras.DadosCompras,
    serie: compras.SerieMensal,
    lista: Sequence[compras.Sugestao],
    efeito: compras.EfeitoCaixa | None,
    horizonte: int,
    fechado: bool,
    med: Decimal,
) -> list[KpiVg]:
    atual = d.meses.get(serie.atual, compras.MesCompras(ZERO, 0)).valor
    desvio = (atual / med - 1) * CEM if med > 0 else ZERO
    periodo = (
        f"Compras de {nome_mes(serie.atual)}" if fechado else f"Compras de 1º a {dia_mes(d.ref)}"
    )
    meses_t = [*serie.meses[-MESES_GRAFICO:], serie.atual]
    itens = [
        KpiVg(
            rotulo=f"Comprado em {nome_mes(serie.atual)}"
            if fechado
            else f"Comprado até {dia_mes(d.ref)}",
            valor=brl(atual, compacto=False),
            curto=f"mediana {moeda(med)}",
            delta=_pct_sinal(desvio),
            delta_ruim=arredondado(desvio, 0) > 0,
            status=compras._status_mes(atual, med),
            explicacao=(
                f"{periodo}, contra a mediana do que a empresa comprou por mês nos últimos 12 "
                f"meses fechados ({moeda(med)}). Ainda não há orçamento de compras: a mediana é "
                "a régua, como no painel Compras."
            ),
            tendencia=Tendencia(
                rotulos=[rotulo_eixo(m) for m in meses_t],
                real=[q(d.meses.get(m, compras.MesCompras(ZERO, 0)).valor, 0) for m in meses_t],
                referencia=[q(med, 0)] * len(meses_t),
                unidade="brl",
                casas=2,
                nomes=NomesTendencia(real="Comprado", referencia="Mediana"),
            ),
            tela_destino=TELA,
        )
    ]
    com = [s for s in lista if s.valor > 0]
    n = plural(len(com), "produto", "produtos")
    itens.append(
        KpiVg(
            rotulo="Sugestão de compra",
            valor=brl(sum((s.valor for s in com), ZERO), compacto=False),
            curto=f"{n}, {horizonte} dias",
            status=efeito.status if efeito is not None and com else None,
            explicacao=(
                f"O que comprar para repor o mínimo dos próximos {horizonte} dias, em {n}."
                + (
                    " O status é o do caixa: o menor saldo dos próximos 60 dias com os "
                    "pagamentos desses pedidos, contra o caixa mínimo."
                    if efeito is not None and com
                    else ""
                )
            ),
            tela_destino=TELA,
        )
    )
    if d.prazo_recente is not None:
        prazo = arredondado(d.prazo_recente, 0)
        delta: str | None = None
        ruim: bool | None = None
        status: Status | None = None
        if d.prazo_clientes is not None:
            clientes = arredondado(d.prazo_clientes, 0)
            curto = f"recebe em {_dias(clientes)}"
            dif = prazo - clientes
            delta = (MENOS if dif < 0 else "+") + _dias(abs(dif))
            ruim = d.prazo_recente < d.prazo_clientes
            status = "saudavel" if d.prazo_recente >= d.prazo_clientes else "atencao"
        else:
            curto = "nas compras dos últimos 3 meses"
        itens.append(
            KpiVg(
                rotulo="Prazo de pagamento",
                valor=Valor(valor=prazo, unidade="dias", casas=0),
                curto=curto,
                delta=delta,
                delta_ruim=ruim,
                status=status,
                explicacao=(
                    "Em quantos dias, em média, a empresa paga os fornecedores"
                    + (
                        ", contra o prazo em que os clientes pagam: a diferença sai do caixa."
                        if d.prazo_clientes is not None
                        else ", nas compras dos últimos 3 meses."
                    )
                ),
                tela_destino=TELA,
            )
        )
    if d.transito is not None:
        itens.append(
            KpiVg(
                rotulo="Em trânsito",
                valor=brl(sum(d.transito.values(), ZERO), compacto=False),
                curto="pedidos não recebidos",
                explicacao=(
                    f"Pedidos de compra feitos nos últimos {compras.DIAS_TRANSITO} dias e ainda "
                    "não recebidos."
                ),
                tela_destino=TELA,
            )
        )
    return itens


# ---------- blocos ----------


def bloco_mes(d: compras.DadosCompras, serie: compras.SerieMensal, med: Decimal) -> BlocoComprasMes:
    meses = serie.meses[-MESES_GRAFICO:]
    atual = d.meses.get(serie.atual, compras.MesCompras(ZERO, 0)).valor
    parcial = mes_parcial(d.ref)
    fim = ultimo_dia_do_mes(serie.atual)
    faltam = (fim - d.ref).days
    projetado = atual + med * Decimal(faltam) / fim.day if parcial else None
    nome = nome_mes(serie.atual)
    if parcial and projetado is not None:
        detalhe = (
            f" Em {nome}, a parte cheia é o comprado até {dia_mes(d.ref)} ({moeda(atual)}) e a "
            f"listrada é a projeção: o comprado mais a parte da mediana dos {faltam} dias que "
            f"faltam ({moeda(projetado - atual)}), {moeda(projetado)} no mês, contra a "
            f"mediana de {moeda(med)}."
        )
        simples = (
            f" Em {nome}, a parte cheia é o que já foi comprado e a listrada é onde o mês deve "
            "fechar."
        )
    else:
        detalhe = f" Em {nome}, {moeda(atual)}, contra a mediana de {moeda(med)}."
        simples = ""
    return BlocoComprasMes(
        tipo="compras-mes",
        titulo=f"Compras em {len(meses) + 1} meses",
        explicacao=(
            "Quanto a empresa comprou em cada mês contra a mediana mensal dos últimos 12 meses "
            "fechados (o traço tracejado), a régua enquanto não há orçamento de compras. Coluna "
            "laranja: passou da mediana; cinza: ficou dentro." + detalhe
        ),
        explicacao_simples=(
            "Cada coluna é quanto a empresa comprou num mês. O traço tracejado é quanto ela "
            "costuma comprar num mês (a mediana dos últimos 12). Coluna laranja passou desse "
            "valor; cinza ficou dentro." + simples
        ),
        rotulos=[rotulo_eixo(m) for m in [*meses, serie.atual]],
        real=[q(d.meses[m].valor, 0) for m in meses] + [q(atual, 0)],
        orcado=[q(med, 0)] * (len(meses) + 1),
        acima=[d.meses[m].valor > med for m in meses]
        + [(projetado if projetado is not None else atual) > med],
        parcial=parcial,
        rotulo_parcial=f"até {dia_mes(d.ref)}" if parcial else mes_ano(serie.atual),
        projetado=None if projetado is None else q(projetado, 0),
        rotulo_projecao="projeção",
        legenda=LegendaComprasMes(
            comprado="Comprado", acima="Acima da mediana", orcado="Mediana", projecao="Projeção"
        ),
    )


def bloco_sugestao(
    d: compras.DadosCompras,
    lista: Sequence[compras.Sugestao],
    efeito: compras.EfeitoCaixa | None,
    horizonte: int,
) -> BlocoSugestao | None:
    com = [s for s in lista if s.valor > 0]
    if not com:
        return None
    urgentes = sorted(com, key=lambda s: (not s.zerado, s.cobertura, s.p.nome))[:URGENTES]
    minimos = {q(s.dias_minimo, 1) for s in urgentes}
    comum = next(iter(minimos)) if len(minimos) == 1 else None
    abaixo = [s for s in lista if s.abaixo]
    zerados = sum(1 for s in abaixo if s.zerado)
    if abaixo:
        quadro_abaixo = ResumoSugestaoVgx(
            numero=numero(Decimal(len(abaixo))),
            texto="produto abaixo do mínimo" if len(abaixo) == 1 else "produtos abaixo do mínimo",
            detalhe=(f"{zerados} {'zerado' if zerados == 1 else 'zerados'}" if zerados else None),
            status="critico" if zerados else "atencao",
        )
    else:
        quadro_abaixo = ResumoSugestaoVgx(
            numero="0", texto="nenhum produto abaixo do mínimo", status="saudavel"
        )
    total = sum((s.valor for s in com), ZERO)
    traco = (
        f"o traço é o mínimo, {_dias(comum)}"
        if comum is not None
        else "o traço é o mínimo de cada produto"
    )
    return BlocoSugestao(
        tipo="sugestao",
        titulo="Sugestão de compra: os mais urgentes",
        explicacao=(
            f"Os {len(urgentes)} produtos mais urgentes da sugestão de compra: a barra mostra "
            f"para quantos dias o estoque de hoje dá, contra o horizonte de {horizonte} dias "
            f"({traco}). Embaixo, quantos produtos estão abaixo do mínimo e quantos itens a "
            "sugestão manda repor."
        ),
        explicacao_simples=(
            "Os produtos que precisam ser comprados primeiro. A barrinha mostra para quantos "
            "dias o estoque de hoje ainda dá; o traço é o mínimo. Vermelho: zerado ou quase "
            "acabando, comprar já. Laranja: abaixo do mínimo. À direita, quanto comprar."
        ),
        colunas=["Produto", "Dias de estoque (traço: mínimo)", "Comprar"],
        linhas=[
            LinhaSugestaoVgx(
                produto=s.p.nome,
                motivo=_motivo(s),
                status=_status_linha(s),
                dias=ZERO if s.zerado else q(s.cobertura, 1),
                rotulo_dias="zerado" if s.zerado else _dias(s.cobertura),
                quantidade=_quantidade(d, s),
                valor=moeda(s.valor),
                dias_minimo=None if comum is not None else q(s.dias_minimo, 1),
            )
            for s in urgentes
        ],
        dias_ideal=Decimal(horizonte),
        dias_minimo=comum,
        resumo=[
            quadro_abaixo,
            ResumoSugestaoVgx(
                numero=numero(Decimal(len(com))),
                texto=f"{'item' if len(com) == 1 else 'itens'} a repor em {horizonte} dias",
                detalhe=moeda(total),
                status=efeito.status if efeito is not None else "atencao",
            ),
        ],
        rotulo_link="Ver o item →"
        if len(com) == 1
        else f"Ver os {numero(Decimal(len(com)))} itens →",
    )


# ---------- a seção ----------


def montar_secao(d: compras.DadosCompras, escopo: str | None) -> Secao | None:
    """A seção a partir dos dados do painel (função pura, para os testes). None sem a
    mediana. Com a data no último dia do mês, o mês está fechado."""
    fechado = not mes_parcial(d.ref)
    serie = compras.serie_mensal(d)
    if serie.mediana is None or serie.mediana <= 0:
        return None
    med = serie.mediana
    horizonte = int(compras.FILTRO_HORIZONTE.filtro.padrao or 15)
    lista = compras.sugestoes(d, horizonte, Decimal(1))
    efeito = compras.efeito_caixa(d.caixa, lista) if d.caixa is not None else None
    blocos: list[BlocoPar] = [bloco_mes(d, serie, med)]
    sug = bloco_sugestao(d, lista, efeito, horizonte)
    if sug is not None:
        blocos.append(sug)

    atual = d.meses.get(serie.atual, compras.MesCompras(ZERO, 0)).valor
    pct = arredondado(atual / med * CEM, 0)
    if atual > med and fechado:
        resumo = (
            f"Em {nome_mes(serie.atual)}, comprou {numero(pct - 100)}% acima da mediana de um mês"
        )
    elif atual > med:
        resumo = f"Já comprou {numero(pct - 100)}% acima da mediana de um mês inteiro"
    elif fechado:
        resumo = f"Comprou {numero(pct)}% da mediana em {nome_mes(serie.atual)}"
    else:
        resumo = f"Comprou {numero(pct)}% da mediana de um mês até {dia_mes(d.ref)}"
    abaixo = sum(1 for s in lista if s.abaixo)
    if abaixo:
        resumo += f", com {plural(abaixo, 'produto abaixo', 'produtos abaixo')} do mínimo"
    return Secao(
        id="compras",
        titulo="Compras",
        modulo="Distribuidora",
        escopo=escopo,
        resumo=resumo + ".",
        kpis=kpis(d, serie, lista, efeito, horizonte, fechado, med),
        cartoes=[
            CartaoVgxPar(
                tipo="vgx-par",
                id="compras-par",
                titulo="Compras em 6 meses e sugestão de compra",
                tela_destino=TELA,
                proporcao="minmax(0, 5fr) minmax(0, 7fr)" if len(blocos) == 2 else None,
                blocos=blocos,
            )
        ],
        indicadores=[],
    )


def secao_compras(ctx: ContextoConsolidado, data: date) -> SecaoDoMes | None:
    """None sem unidade da Distribuidora somada, sem fonte de compras ou sem mediana."""
    do_setor = ctx.empresas_do_setor(DISTRIBUIDORA)
    if not do_setor:
        return None
    escopo = None
    if len(do_setor) < len(ctx.empresas):
        # outras unidades somadas: só as da Distribuidora
        ctx = replace(ctx, empresas=do_setor, unidades=do_setor)
        escopo = rotulo_escopo_secao({DISTRIBUIDORA})
    # a data da posição faz o papel da data da carga do painel
    d = compras.ler_dados(ctx, UltimaCarga(data_snapshot=data, fim=None))
    if d is None:
        return None
    secao = montar_secao(d, escopo)
    return None if secao is None else SecaoDoMes(secao=secao, mes=data.replace(day=1))
