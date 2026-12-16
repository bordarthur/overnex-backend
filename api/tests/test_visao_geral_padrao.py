"""Visão geral no padrão visual M3.8 (app/telas/visao_geral/padrao.py) — sem banco."""

from datetime import date
from decimal import Decimal
from typing import Any

from app.farol.parametro import PADROES, deslocado
from app.telas.calendario import feriados_nacionais
from app.telas.paineis import base, vendas
from app.telas.visao_geral import padrao
from app.telas.visao_geral.contra_referencia import gauge
from app.telas.visao_geral.contrato import (
    CartaoCobertura,
    CartaoInadimplencia,
    CartaoVgxAndamento,
    CartaoVgxJanelas,
    Gauge,
    Indicador,
    IndicadorPeriodo,
    Kpi,
    KpiVg,
    PeriodosIndicador,
    Secao,
    Tendencia,
    Valor,
    VisaoGeralPayload,
)
from app.telas.visao_geral.financeiro import cartao_inadimplencia, cartao_proximos_dias
from app.telas.visao_geral.texto import moeda
from tests.test_financeiro import HOJE, _carteira, _serie
from tests.test_paineis_regras import OUTUBRO, ULTIMA_VENDA, _dados_vendas, _metas

D = Decimal


def _indicador(id_: str, nome: str, referencia: str = "orçado: 70,0%") -> Indicador:
    periodo = IndicadorPeriodo(
        status="saudavel",
        valor=Valor(valor=D(70), unidade="pct", casas=1),
        ponteiro=D(50),
        delta=None,
        delta_ruim=False,
        referencia=referencia,
    )
    return Indicador(
        id=id_,
        nome=nome,
        origem="dw",
        gauge=Gauge(min=D(60), max=D(80), meta=D(70), unidade="pct", faixas=[]),
        periodos=PeriodosIndicador(mes=periodo, ano=periodo),
        tendencia=Tendencia(rotulos=["out"], real=[D(70)], unidade="pct"),
    )


def _secao(id_: str, **campos: Any) -> Secao:
    return Secao(
        id=id_,
        titulo=id_.capitalize(),
        modulo=None,
        resumo="",
        kpis=campos.pop("kpis", []),
        cartoes=campos.pop("cartoes", []),
        indicadores=campos.pop("indicadores", []),
    )


def test_kpi_antigo_vira_o_do_padrao() -> None:
    k = Kpi(rotulo="CMV do mês", valor=Valor(valor=D(66), unidade="pct"), contexto="orçado 65,9%")
    novo = padrao.kpi_vg(k, "resultado")
    assert novo == KpiVg(
        rotulo="CMV do mês",
        valor=Valor(valor=D(66), unidade="pct"),
        curto="orçado 65,9%",
        tela_destino="resultado",
    )
    # o que já é do padrão só ganha o link, se não tem
    assert padrao.kpi_vg(novo, "vendas").tela_destino == "resultado"


def test_indicador_ganha_referencia_curta_e_regra() -> None:
    i = padrao.indicador_vg(_indicador("cmv", "CMV"))
    assert i.periodos.mes.curto == "orçado 70,0%"
    assert i.regra == padrao.REGRA_INDICADOR
    longa = padrao.indicador_vg(
        _indicador("x", "X", "média de maio a outubro, sem os meses atípicos: 64,2%")
    )
    # longa demais para a linha: o front mostra a referência inteira
    assert longa.periodos.mes.curto is None


def test_regra_com_a_frase_do_lado_bom_do_velocimetro() -> None:
    # maior é melhor: vendas contra a meta, atenção acima de 115
    vendas = padrao.indicador_vg(
        _indicador("v", "V").model_copy(update={"gauge": gauge(PADROES["vendas_meta"], "pct")})
    )
    frase = "Longe demais do outro lado pede atenção: no velocímetro, atenção acima de 115,0%."
    assert vendas.regra == f"{padrao.REGRA_INDICADOR} {frase}"
    # menor é melhor, com a regra do indicador (o CMV de 70%): atenção abaixo de 64,6%
    cmv = _indicador("c", "C").model_copy(
        update={
            "gauge": gauge(deslocado(PADROES["cmv"], D(70)), "pct"),
            "regra": "Contra o orçado.",
        }
    )
    assert padrao.indicador_vg(cmv).regra == (
        "Contra o orçado. Longe demais do outro lado pede atenção: no velocímetro, atenção "
        "abaixo de 64,6%."
    )
    # a frase não se repete (o demo já a traz) e não aparece sem as faixas
    assert padrao.indicador_vg(padrao.indicador_vg(cmv)).regra == padrao.indicador_vg(cmv).regra
    assert padrao.frase_alem(_indicador("x", "X").gauge) is None


def test_custos_com_o_acelerador_e_os_4_primeiros() -> None:
    nomes = ["CMV de bovinos", "CMV de aves", "CMV de suínos", "CMV de embutidos", "CMV de peixes"]
    s = padrao.no_padrao(
        _secao("custos", indicadores=[_indicador(f"i{k}", n) for k, n in enumerate(nomes)])
    )
    assert s.estilo_indicadores == "acelerador"
    assert s.rotulo_meta == "orçado"
    assert (s.altura_grafico, s.colunas, s.mostrar_primeiros) == (76, 4, 4)
    assert s.rotulo_mais == "Ver também CMV de peixes"
    assert s.rotulo_menos == "Esconder"
    # com até 4, sem o botão
    quatro = padrao.no_padrao(_secao("custos", indicadores=[_indicador("a", "A")]))
    assert quatro.mostrar_primeiros is None


def test_resultado_com_o_grafico_alto() -> None:
    s = padrao.no_padrao(_secao("resultado", indicadores=[_indicador("m", "Margem EBITDA")]))
    assert s.grafico_alto is True
    assert s.rotulo_meta == "orçado"


def test_financeiro_cascata_no_lugar_dos_proximos_dias_e_sem_cobertura() -> None:
    proximos = cartao_proximos_dias(
        HOJE, {7: D(100), 15: D(200), 30: D(400)}, {7: D(50), 15: D(80), 30: D(500)}, D(600)
    )
    inad = cartao_inadimplencia(HOJE, _carteira(), _serie("5.6", "6.0"), PADROES["inadimplencia"])
    assert inad is not None
    cobertura = CartaoCobertura.model_validate(
        {
            "tipo": "cobertura",
            "titulo": "Cobertura",
            "subtitulo": "",
            "status": "saudavel",
            "dias": {"valor": 10, "unidade": "dias"},
            "texto": [],
            "nota": "",
            "regua": {
                "total": 30,
                "cobertos": 10,
                "referencia": 20,
                "rotuloCobertos": "",
                "rotuloReferencia": "",
                "inicio": "",
                "fim": "",
            },
            "serie": {
                "titulo": "",
                "rotulos": [],
                "valores": [],
                "media": {"valor": 1, "rotulo": ""},
            },
        }
    )
    s = padrao.no_padrao(_secao("financeiro", cartoes=[proximos, cobertura, inad]))

    janelas, inad_vg = s.cartoes
    assert isinstance(janelas, CartaoVgxJanelas)
    assert janelas.id == "janelas"
    assert janelas.titulo == "Caixa nos próximos dias"
    assert janelas.janela_padrao == 2
    # o status é o do fim da janela de 30 dias no primeiro modo: sai mais do que entra
    assert janelas.status == "atencao"
    assert janelas.janelas == proximos.janelas
    assert isinstance(inad_vg, CartaoInadimplencia)
    assert inad_vg.explicacao_simples
    assert inad_vg.tela_destino == "receber-pagar"


def _calculo(ultimo: date = ULTIMA_VENDA) -> vendas.Calculo:
    fer = frozenset(feriados_nacionais(2025) | feriados_nacionais(2026))
    dados = _dados_vendas()
    mp = base.MesPainel(
        mes=OUTUBRO,
        ultimo_dia=ultimo,
        fechado=False,
        feriados=frozenset(d for d in fer if d.month == 10 and d.year == 2026),
        du_mes=21,
        du_passados=7,
    )
    return vendas.Calculo(
        mp=mp,
        atual=dados.meses[OUTUBRO],
        dados=dados,
        metas=_metas(),
        escolhidos=None,
        feriados_historico=fer,
    )


def test_vendas_com_o_topo_do_painel_e_o_andamento() -> None:
    antes = _secao(
        "vendas",
        indicadores=[
            _indicador("vendas-meta", "Vendas contra a meta"),
            _indicador("ticket-pedido", "Ticket por pedido", "meta: R$ 2.934"),
        ],
    )
    s = padrao.secao_vendas(antes, _calculo())

    assert [k.rotulo for k in s.kpis] == [
        "Vendido até 09/10",
        "Meta do mês",
        "Projeção do mês",
        "Nova meta diária",
    ]
    assert all(isinstance(k, KpiVg) and k.tela_destino == "vendas" for k in s.kpis)
    assert s.estilo_indicadores == "linha"
    # o velocímetro de vendas contra a meta sai (os kpis e o andamento já contam)
    assert [i.id for i in s.indicadores] == ["ticket-pedido"]
    assert s.indicadores[0].periodos.mes.curto == "meta R$ 2.934"
    (andamento,) = s.cartoes
    assert isinstance(andamento, CartaoVgxAndamento)
    assert len(andamento.acumulado.dias) == 31
    assert andamento.acumulado.hoje == 8
    assert andamento.acumulado.meta[-1] == 3100
    assert len(andamento.por_dia.dias) == 21
    futuros = [d for d in andamento.por_dia.dias if d.futuro]
    assert all(d.status is None for d in futuros)
    assert andamento.por_dia.subiu is True
    assert andamento.mensal.real[-1] is None
    assert len(andamento.mensal.rotulos) == 13
    # o nome fica na legenda; os rótulos do fim do gráfico trazem só o valor
    assert andamento.mensal.rotulo_projecao.startswith("R$ ")
    assert andamento.mensal.rotulo_meta == moeda(andamento.mensal.meta[-1])
    assert andamento.mensal.legenda.projecao == "Projeção"
    assert andamento.mensal.legenda.meta == "Meta"
    assert s.resumo.startswith("No ritmo atual, o mês fecha em ")

    # o payload inteiro valida no contrato
    VisaoGeralPayload(
        tela="visao-geral",
        versao_contrato="1.0",
        cliente={"nome": "X", "sigla": "X", "logo_url": None},  # type: ignore[arg-type]
        dados_ate=None,
        atualizado_em=None,
        periodos=[],
        secoes=[s],
    ).model_dump(mode="json", by_alias=True, exclude_defaults=True)


def test_vendas_sem_o_calculo_do_painel_fica_com_os_kpis_convertidos() -> None:
    k = Kpi(rotulo="Faturado em outubro", valor=Valor(valor=D(1), unidade="brl"), contexto="x")
    s = padrao.secao_vendas(_secao("vendas", kpis=[k]), None)
    assert [x.curto for x in s.kpis] == ["x"]
    assert s.cartoes == []


# ---------- seção Estoque ----------


def _produto(codigo: str, secao: str | None, estoque_: int, custo_ano: int, **kw: Any) -> Any:
    from app.telas.paineis import estoque

    return estoque.Produto(
        codigo=codigo,
        nome=codigo,
        familia="F",
        secao=secao,
        faturado=D(custo_ano) * D("1.3"),
        custo_vendas=D(custo_ano),
        estoque=D(estoque_),
        ultima_venda=date(2026, 10, 10) if custo_ano else None,
        # 100 por dia nos 60 dias: ideal de 10 dias = 1.000
        venda_dia=D(100) if custo_ano else D(0),
        **kw,
    )


def test_secao_estoque_real_ideal_e_saude() -> None:
    from app.telas.visao_geral import estoque as vg_estoque

    hoje = date(2026, 10, 12)
    produtos = [
        _produto("a", "BOVINOS", 1000, 36500),  # no ideal: excesso, nada preso
        _produto("b", "BOVINOS", 2000, 36500),  # excesso (2×)
        _produto("c", "AVES", 300, 36500),  # abaixo do ideal
        _produto("d", "AVES", 0, 36500),  # zerado
        _produto("e", None, 500, 0),  # parado (sem venda): só estoque, sem ideal
    ]
    s = vg_estoque.montar_secao(produtos, hoje, None)

    assert s is not None
    assert (s.id, s.modulo, s.escopo) == ("estoque", "Distribuidora", None)
    assert [k.rotulo for k in s.kpis] == [
        "Valor em estoque",
        "Acima do ideal",
        "Abaixo do ideal",
        "Cobertura média",
    ]
    assert all(isinstance(k, KpiVg) and k.tela_destino == "estoque" for k in s.kpis)
    # os mesmos destaques do painel: desvio, referência, explicação e regra
    valor, acima, _, cobertura = s.kpis
    # 3.800 contra o ideal de 4.000 (4 × 1.000): −5%, dentro da faixa (azul)
    assert (valor.delta, valor.delta_ruim, valor.curto) == ("−5%", False, "ideal R$ 4 mil")
    # 1.000 do b e os 500 do parado: 39% do estoque
    assert (acima.curto, acima.status) == ("39% do estoque · 2 produtos", "critico")
    assert acima.regra is not None
    assert cobertura.regra is not None
    assert all(k.explicacao for k in s.kpis)
    (par,) = s.cartoes
    assert par.tipo == "vgx-par"
    real_ideal, saude = par.blocos
    linhas = {ln.nome: ln for ln in real_ideal.linhas}
    # bovinos: 3.000 contra 2.000 = +50%
    assert (linhas["Bovinos"].desvio, linhas["Bovinos"].status) == ("+50%", "atencao")
    # aves: 300 contra 2.000 = −85%
    assert (linhas["Aves"].desvio, linhas["Aves"].desvio_texto) == ("−85%", "abaixo")
    # o produto sem seção e sem venda vai para "Outros" (sem ideal: fora da comparação)
    assert "Outros" not in linhas
    assert "60 dias" in real_ideal.explicacao
    # as duas faixas do BI da PJ
    # só a linha por produtos (na de valor, um item caro tomava a barra inteira)
    (qtd,) = saude.linhas
    assert qtd.rotulo == "Em produtos"
    assert [p.nome for p in qtd.partes] == ["Em excesso", "Abaixo do ideal"]
    assert sum(p.percentual for p in qtd.partes) == 100
    assert [p.valor for p in qtd.partes] == [3, 2]
    assert qtd.partes[1].texto == "2 · 1 zerado"
    assert s.resumo.endswith("em 12/10.")
    assert "abaixo do ideal" in s.resumo


def test_secao_estoque_so_com_a_distribuidora() -> None:
    from uuid import UUID

    from app.core.db import Sessao
    from app.seguranca.acesso import ContextoConsolidado
    from app.seguranca.auth import UsuarioToken
    from app.telas.visao_geral import estoque as vg_estoque

    sessao = Sessao(conn=object(), usuario=UsuarioToken(id_autenticacao=UUID(int=1)))  # type: ignore[arg-type]
    ctx = ContextoConsolidado(
        sessao=sessao,
        usuario_id=UUID(int=2),
        cliente_id=UUID(int=3),
        unidades=None,
        empresas=(UUID(int=4),),
        papel="gestor",
        codigo_tela="VG-01",
        ve_dado_nominal=True,
        setor_das_empresas=((UUID(int=4), "industria"),),
    )
    assert vg_estoque.secao_estoque(ctx, date(2026, 10, 12)) is None
