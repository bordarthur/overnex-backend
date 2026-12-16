"""Seções da Visão geral no padrão visual M3.8 (mockup M3.5.7, contrato em
src/contracts/visaoGeral.ts, visaoGeralNovo.ts e padrao.ts do front).

Passa por cima das seções prontas, sem mudar as contas de cada uma:

- Vendas: o topo é o mesmo do painel de Vendas (Vendido até hoje, Meta do mês, Projeção do
  mês e Nova meta diária, de app.telas.paineis.vendas), o cartão `vgx-andamento` (acumulado,
  dia a dia e 13 meses) no lugar do velocímetro "Vendas contra a meta", e os outros
  indicadores numa linha de números;
- Custos: cartões com o acelerador, 4 por linha, os 4 primeiros abertos;
- Resultado: minigráfico alto;
- Financeiro: a cascata `vgx-janelas` no lugar de `proximos-dias`; sai a `cobertura` (o
  mockup não tem); `explicacaoSimples` e o link "Ver painel" nos cartões grandes;
- todas: kpis no formato novo (`KpiVg`: a referência em `curto`, o link da seção), e nos
  indicadores a referência curta (`curto`) e a regra do status.

O status dos kpis e dos indicadores continua o das faixas do parâmetro de cada um
(app/farol): a regra que vai na caixa diz isso, não os limites do manual.
"""

from collections.abc import Sequence
from decimal import Decimal

from app.telas.paineis.formato import CEM, SEMANA_NOME, lista, nome_mes
from app.telas.paineis.vendas import (
    Calculo,
    acumulado,
    destaques,
    dias_ritmo,
)
from app.telas.regras_m38 import status_contra
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import (
    AcumuladoAndamento,
    CartaoCobertura,
    CartaoInadimplencia,
    CartaoPagarLancado,
    CartaoProximosDias,
    CartaoSecao,
    CartaoVgxAndamento,
    CartaoVgxJanelas,
    DiaAcumulado,
    DiaPorDia,
    Gauge,
    Indicador,
    IndicadorPeriodo,
    Kpi,
    KpiVg,
    LegendaAcumulado,
    LegendaMensalAndamento,
    LegendaPorDia,
    MensalAndamento,
    PorDiaAndamento,
    RotulosAcumulado,
    RotulosPorDia,
    Secao,
)
from app.telas.visao_geral.financeiro import cascata
from app.telas.visao_geral.texto import moeda, numero

ZERO = Decimal(0)

# o link "Ver painel →" da caixa de cada seção
TELA_DA_SECAO = {
    "vendas": "vendas",
    "custos": "resultado",
    "resultado": "resultado",
    "financeiro": "receber-pagar",
}
REGRA_INDICADOR = (
    'O status sai das faixas do parâmetro do indicador (o "Parâmetro" na caixa), contra a '
    "referência ao lado. Regra provisória: os limites vão ser ajustáveis por empresa."
)
# Custos: os primeiros indicadores abertos; o resto no botão
CUSTOS_ABERTOS = 4
# a referência curta só quando cabe na linha do cartão
CURTO_MAXIMO = 32


# ---------- comum ----------


def kpi_vg(k: KpiVg | Kpi, tela_destino: str | None) -> KpiVg:
    """Kpi antigo → o do padrão: o `contexto` vira a referência curta."""
    if isinstance(k, KpiVg):
        return k if k.tela_destino else k.model_copy(update={"tela_destino": tela_destino})
    return KpiVg(
        rotulo=k.rotulo,
        valor=k.valor,
        curto=k.contexto,
        status=k.status,
        tela_destino=tela_destino,
    )


def curto(referencia: str) -> str | None:
    """ "orçado: 70,0%" → "orçado 70,0%"; longa demais, None (o front usa a `referencia`,
    que vai inteira na caixa)."""
    texto = referencia.replace(": ", " ")
    return texto if len(texto) <= CURTO_MAXIMO else None


def _periodo(p: IndicadorPeriodo) -> IndicadorPeriodo:
    return p if p.curto else p.model_copy(update={"curto": curto(p.referencia)})


def frase_alem(g: Gauge) -> str | None:
    """A frase do lado "bom" do velocímetro (desde 15/12/2026), lida das faixas: a atenção
    pequena na ponta oposta à faixa crítica. Ex.: "Longe demais do outro lado pede atenção:
    no velocímetro, atenção acima de 115,0%." None se essa faixa não aparece no arco (só com
    um `atencao_alem` além da ponta)."""
    if len(g.faixas) < 2:
        return None
    primeira, ultima = g.faixas[0], g.faixas[-1]
    if primeira.status == "critico" and ultima.status == "atencao" and ultima.de > g.meta:
        sentido, limite = "acima", ultima.de
    elif ultima.status == "critico" and primeira.status == "atencao" and primeira.ate < g.meta:
        sentido, limite = "abaixo", primeira.ate
    else:
        return None
    sufixo = {"pct": "%", "pp": " p.p."}.get(g.unidade, "")
    return (
        "Longe demais do outro lado pede atenção: no velocímetro, atenção "
        f"{sentido} de {numero(Decimal(limite), 1)}{sufixo}."
    )


def indicador_vg(i: Indicador) -> Indicador:
    periodos = i.periodos.model_copy(
        update={"mes": _periodo(i.periodos.mes), "ano": _periodo(i.periodos.ano)}
    )
    regra = i.regra or REGRA_INDICADOR
    frase = frase_alem(i.gauge)
    if frase and frase not in regra:
        regra = f"{regra} {frase}"
    return i.model_copy(update={"periodos": periodos, "regra": regra})


def _nome_referencia(indicadores: Sequence[Indicador]) -> str | None:
    """O nome da referência no acelerador ("orçado", "média de 6 meses"): o começo da
    referência do primeiro indicador."""
    if not indicadores:
        return None
    ref = indicadores[0].periodos.mes.referencia
    return ref.split(":")[0].strip() if ":" in ref else None


# ---------- Financeiro ----------

EXPLICACAO_SIMPLES = {
    "pagar-lancado": (
        "Mostra se as contas a pagar dos próximos dias já estão todas no sistema. Se o que "
        "está lançado é bem menor do que a empresa costuma pagar num mês, faltam contas, e o "
        "caixa vai parecer melhor do que é."
    ),
    "inadimplencia": (
        "De cada R$ 100 que os clientes devem, quanto já venceu e não foi pago. A barra "
        "separa o que venceu há pouco do que venceu há muito tempo, que é mais difícil de "
        "receber."
    ),
}


def cartoes_financeiro(cartoes: Sequence[CartaoSecao]) -> list[CartaoSecao]:
    saida: list[CartaoSecao] = []
    for c in cartoes:
        if isinstance(c, CartaoProximosDias):
            saida.append(
                CartaoVgxJanelas(tipo="vgx-janelas", **cascata(c, "janelas", "fluxo-caixa"))
            )
        elif isinstance(c, CartaoCobertura):
            # fora do mockup M3.8 (o front ainda desenha, se vier)
            continue
        elif isinstance(c, CartaoPagarLancado | CartaoInadimplencia):
            saida.append(
                c.model_copy(
                    update={
                        "explicacao_simples": EXPLICACAO_SIMPLES[c.tipo],
                        "tela_destino": "receber-pagar",
                    }
                )
            )
        else:
            saida.append(c)
    return saida


# ---------- Vendas ----------


def cartao_andamento(c: Calculo) -> CartaoVgxAndamento | None:
    """O andamento das vendas do mês: o acumulado, o dia a dia e os 13 meses (só com meta)."""
    ac = acumulado(c)
    meta = c.meta
    if ac is None or meta is None:
        return None
    mp, mes = c.mp, c.mes
    nome = nome_mes(mes)
    falta = c.falta
    acumulado_ = AcumuladoAndamento(
        titulo="Vendas acumuladas no mês",
        unidade="brl",
        explicacao=(
            "A venda somada dia a dia (linha cheia) contra a meta acumulada (a meta do mês "
            "repartida pelos dias úteis, com o peso de cada dia da semana). "
            + (
                f"A projeção mantém o ritmo dos {mp.du_passados} primeiros dias úteis"
                + (
                    "."
                    if ac.acima
                    else f"; o tracejado vermelho é o que precisa vender para chegar a "
                    f"{moeda(meta)}."
                )
                if mp.aberto
                else f"{nome.capitalize()} já fechou."
            )
        ),
        explicacao_simples=(
            "A linha azul é a venda somada dia a dia; a laranja, onde a empresa deveria estar "
            "para bater a meta. Nas faixas cinzas (fim de semana e feriado) ninguém vende."
        ),
        dias=[
            DiaAcumulado(rotulo=f"{d:%d}", data=f"{d:%d/%m}", util=u)
            for d, u in zip(ac.dias, ac.uteis, strict=True)
        ],
        hoje=mp.ultimo_dia.day - 1,
        realizado=ac.realizado,
        meta=ac.meta,
        previsto=ac.previsto,
        necessario=ac.necessario,
        legenda=LegendaAcumulado(
            realizado="Vendido",
            meta="Meta",
            previsto="Projeção",
            necessario="Para bater a meta",
            previsto_curto="Proj.",
            folga="sem venda",
        ),
        rotulos=RotulosAcumulado(
            hoje=moeda(c.vendido), previsto=moeda(c.projecao), meta=moeda(meta)
        ),
    )

    ritmo = dias_ritmo(c)
    necessario = c.necessario
    por_dia = PorDiaAndamento(
        titulo="Venda por dia útil",
        unidade="brl",
        explicacao=(
            "Venda de cada dia útil contra a meta do dia (o traço). Azul: bateu a meta do dia; "
            "laranja: ficou abaixo."
            + (
                " Os dias que faltam estão na nova meta do dia: a meta ajustada para cobrir os "
                f"{moeda(falta)} que faltam."
                if necessario is not None and c.subiu
                else ""
            )
        ),
        explicacao_simples=(
            "Cada barra é um dia de trabalho, e o traço em cima é a meta daquele dia. As "
            "barras listradas são os dias que ainda faltam."
        ),
        dias=[
            DiaPorDia(
                rotulo=d.rotulo,
                data=f"{dia:%d/%m}",
                meta=d.meta,
                valor=d.valor,
                status=d.status if not d.futuro else None,
                futuro=d.futuro,
                subiu=d.subiu,
                detalhe=d.detalhe,
            )
            for dia, d in zip(c.uteis, ritmo, strict=True)
        ],
        legenda=LegendaPorDia(
            realizado="Vendido",
            meta="Meta do dia",
            necessario="Nova meta",
            saudavel="Bateu a meta",
            atencao="Abaixo",
        ),
        rotulos=RotulosPorDia(
            necessario=(
                (
                    f"Nova meta: {moeda(necessario)} por dia, em média"
                    if c.subiu
                    else f"Nova meta: {moeda(necessario)} por dia (a meta não baixa)"
                )
                if necessario is not None
                else ""
            ),
            curto=f"{moeda(necessario)} por dia, em média" if necessario is not None else "",
        ),
        subiu=c.subiu,
    )

    meses = [m for m in c.historico if c.metas.de(m, c.escolhidos) is not None]
    mensal = MensalAndamento(
        titulo=f"Vendas nos últimos {len(meses)} meses",
        unidade="brl",
        explicacao=(
            "Vendido em cada mês contra a meta" + (f"; {nome} na projeção." if mp.aberto else ".")
        ),
        explicacao_simples="Uma barra por mês, com o traço da meta em cima.",
        rotulos=[rotulo_eixo(m) for m in [*meses, mes]],
        real=[*(c.dados.meses[m].valor for m in meses), None],
        meta=[*(c.metas.de(m, c.escolhidos) or ZERO for m in meses), meta],
        projecao=c.projecao,
        # Só o valor: o nome vem da legenda (o front escreve os dois, um em cima do outro).
        rotulo_projecao=moeda(c.projecao),
        rotulo_meta=moeda(meta),
        legenda=LegendaMensalAndamento(
            realizado="Vendido", meta="Meta", projecao="Projeção", projecao_curto="Proj."
        ),
    )
    return CartaoVgxAndamento(
        tipo="vgx-andamento",
        id="andamento",
        tela_destino="vendas",
        status=status_contra(c.projecao, meta),
        acumulado=acumulado_,
        por_dia=por_dia,
        mensal=mensal,
    )


def resumo_vendas(c: Calculo) -> str | None:
    """A frase da faixa: onde o mês termina contra a meta e o pior dia."""
    meta = c.meta
    if meta is None:
        return None
    if not c.mp.aberto:
        p = c.vendido / meta * CEM
        nome = nome_mes(c.mes).capitalize()
        return f"{nome} fechou em {moeda(c.vendido)}, {numero(p, 1)}% da meta."
    if c.projecao >= meta:
        return (
            f"No ritmo atual, o mês fecha em {moeda(c.projecao)}, acima da meta de {moeda(meta)}."
        )
    abaixo = [
        d
        for d in c.uteis
        if d <= c.mp.ultimo_dia
        and d in c.meta_dia
        and (c.dados.dias[d].valor if d in c.dados.dias else ZERO) < c.meta_dia[d]
    ]
    dias = (
        f" {lista([f'{SEMANA_NOME[d.weekday()].lower()} {d:%d/%m}' for d in abaixo[-2:]])} "
        "ficaram abaixo da meta do dia."
        if abaixo
        else ""
    )
    return (
        f"No ritmo atual, o mês fecha em {moeda(c.projecao)}, {moeda(meta - c.projecao)} "
        f"abaixo da meta.{dias}"
    )


def secao_vendas(secao: Secao, c: Calculo | None) -> Secao:
    """O topo do painel de Vendas, o andamento e os outros indicadores numa linha."""
    tela = TELA_DA_SECAO["vendas"]
    if c is None:
        return secao.model_copy(
            update={
                "kpis": [kpi_vg(k, tela) for k in secao.kpis],
                "indicadores": [indicador_vg(i) for i in secao.indicadores],
                "estilo_indicadores": "linha",
            }
        )
    kpis = [
        KpiVg(**{k: v for k, v in item if k != "padrao"} | {"tela_destino": tela})
        for item in destaques(c)
    ]
    andamento = cartao_andamento(c)
    # com o andamento, sai o velocímetro "Vendas contra a meta" (os kpis já contam)
    indicadores = [
        indicador_vg(i) for i in secao.indicadores if andamento is None or i.id != "vendas-meta"
    ]
    return secao.model_copy(
        update={
            "kpis": kpis,
            "cartoes": [*secao.cartoes, *([andamento] if andamento is not None else [])],
            "indicadores": indicadores,
            "estilo_indicadores": "linha",
            "resumo": resumo_vendas(c) or secao.resumo,
        }
    )


# ---------- as outras ----------


def no_padrao(secao: Secao) -> Secao:
    """Custos, Resultado, Financeiro (e as que vierem) no padrão M3.8."""
    tela = TELA_DA_SECAO.get(secao.id)
    indicadores = [indicador_vg(i) for i in secao.indicadores]
    campos: dict[str, object] = {
        "kpis": [kpi_vg(k, tela) for k in secao.kpis],
        "indicadores": indicadores,
    }
    if secao.id == "custos":
        campos |= {
            "estilo_indicadores": "acelerador",
            "rotulo_meta": _nome_referencia(indicadores),
            "altura_grafico": 76,
            "colunas": CUSTOS_ABERTOS,
        }
        resto = indicadores[CUSTOS_ABERTOS:]
        if resto:
            campos |= {
                "mostrar_primeiros": CUSTOS_ABERTOS,
                "rotulo_mais": "Ver também " + lista([i.nome for i in resto]),
                "rotulo_menos": "Esconder",
            }
    elif secao.id == "resultado":
        campos |= {"grafico_alto": True, "rotulo_meta": _nome_referencia(indicadores)}
    elif secao.id == "financeiro":
        campos["cartoes"] = cartoes_financeiro(secao.cartoes)
    return secao.model_copy(update=campos)
