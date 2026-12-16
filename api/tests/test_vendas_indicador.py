"""Velocímetro "Vendas contra a meta" e faixas do farol — sem banco."""

import logging
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from app.farol import parametro
from app.farol.parametro import PADROES, Farol, Parametro, farol
from app.farol.status import Faixa
from app.telas.visao_geral.contra_referencia import indicador_contra_referencia
from app.telas.visao_geral.vendas import CLIENTES, PRODUTOS, TICKET, indicador_vendas_meta

PADRAO = PADROES["vendas_meta"]
D = Decimal


def _meses(*valores: int, ano: int = 2026, inicio: int = 4) -> dict[date, Decimal]:
    return {date(ano, inicio + i, 1): D(v) for i, v in enumerate(valores)}


def test_faixas_do_velocimetro_maior_melhor() -> None:
    # 4 faixas num arco simétrico em torno da meta (100), de raio 20 (a escala pedida, de
    # 80 a 110); do lado bom, saudável até 120 − meia largura da atenção (5)
    assert PADRAO.arco() == (D(80), D(120))
    assert PADRAO.limite_alem() == D(115)
    assert PADRAO.faixas() == [
        (D(80), D(90), "critico"),
        (D(90), D(100), "atencao"),
        (D(100), D(115), "saudavel"),
        (D(115), D(120), "atencao"),
    ]


def test_faixas_menor_melhor_espelhadas() -> None:
    f = Farol(
        faixa=Faixa(atencao=D(30), critico=D(60), maior_melhor=False),
        minimo=D(40),
        maximo=D(90),
        meta=D(30),
    )
    # arco de raio 60 (90 − 30); do lado bom (abaixo de 30), saudável até −15 e atenção
    # pequena no começo do arco, sem crítico
    assert f.arco() == (D(-30), D(90))
    assert f.limite_alem() == D(-15)
    assert f.faixas() == [
        (D(-30), D(-15), "atencao"),
        (D(-15), D(30), "saudavel"),
        (D(30), D(60), "atencao"),
        (D(60), D(90), "critico"),
    ]
    assert f.status_no_arco(D(-16)) == "atencao"
    assert f.status_no_arco(D(-100)) == "atencao"


def test_limite_alem_antes_da_atencao_usa_o_padrao_antigo() -> None:
    # atenção e crítico acima da meta (110 e 105), escala de 95 a 105: raio 5, e
    # 5 − 2,5 = +2,5 fica antes da atenção (+10); vale o limite antigo, 10 + 5 = +15
    f = Farol(
        faixa=Faixa(atencao=D(110), critico=D(105)),
        minimo=D(95),
        maximo=D(105),
        meta=D(100),
    )
    assert f.arco() == (D(95), D(105))
    assert f.limite_alem() == D(115)


def test_status_no_arco_segue_a_faixa_do_ponteiro() -> None:
    # dos dois lados da meta; o valor no limite fica na faixa melhor; do lado bom, nunca
    # crítico, nem fora do arco
    casos = [(85, "critico"), (95, "atencao"), (100, "saudavel"), (115, "saudavel")]
    casos += [(D("115.1"), "atencao"), (120, "atencao"), (200, "atencao")]
    for valor, esperado in casos:
        assert PADRAO.status_no_arco(D(valor)) == esperado, valor
    # o status de um lado só (tabelas e kpis) continua saudável acima da meta
    assert PADRAO.status(D(130)) == "saudavel"


def test_limites_alem_do_parametro_e_invalidos() -> None:
    f = replace(PADRAO, atencao_alem=D(105))
    assert f.status_no_arco(D(106)) == "atencao"
    assert f.status_no_arco(D(150)) == "atencao"
    # o arco não depende do lado bom
    assert f.arco() == (D(80), D(120))
    assert f.faixas()[2:] == [(D(100), D(105), "saudavel"), (D(105), D(120), "atencao")]
    try:
        replace(PADRAO, atencao_alem=D(95))
    except ValueError:
        pass
    else:
        raise AssertionError("atencao_alem do lado ruim deveria ser recusado")


def test_ponteiro_fica_no_limite_da_escala() -> None:
    assert PADRAO.ponteiro(D("56.2")) == D(80)
    assert PADRAO.ponteiro(D(95)) == D(95)
    assert PADRAO.ponteiro(D(130)) == D(120)


def test_indicador_mes_ano_e_tendencia() -> None:
    # abr a set: faturado e meta; o ano vai de abr (primeiro mês com os dois) a set
    faturado = _meses(90, 100, 110, 95, 100, 50)
    metas = _meses(100, 100, 100, 100, 100, 100)
    ref = date(2026, 9, 1)

    ind = indicador_vendas_meta(ref, faturado, metas, PADRAO)

    assert ind is not None
    mes, ano = ind.periodos.mes, ind.periodos.ano
    assert (mes.valor.valor, mes.status, mes.ponteiro) == (D(50), "critico", D(80))
    assert mes.delta is not None
    assert mes.delta.valor == D(-50)
    assert mes.delta_ruim
    assert mes.referencia == "R$ 50 contra meta de R$ 100"
    # 545 / 600
    assert ano.valor.valor.quantize(D("0.1")) == D("90.8")
    assert ano.status == "atencao"
    assert ano.referencia == "R$ 545 de abr a set contra meta de R$ 600"
    assert ind.tendencia.rotulos == ["abr-26", "mai-26", "jun-26", "jul-26", "ago-26", "set-26"]
    assert ind.tendencia.real == [D(90), D(100), D(110), D(95), D(100), D(50)]
    assert ind.gauge.meta == D(100)


def test_tendencia_so_com_os_ultimos_6_meses_e_ano_so_do_ano() -> None:
    faturado = _meses(*([100] * 10), ano=2025, inicio=3) | _meses(100, 100, inicio=1)
    metas = dict.fromkeys(faturado, D(100))

    ind = indicador_vendas_meta(date(2026, 2, 1), faturado, metas, PADRAO)

    assert ind is not None
    assert ind.tendencia.rotulos == ["set-25", "out-25", "nov-25", "dez-25", "jan-26", "fev-26"]
    assert ind.periodos.ano.referencia == "R$ 200 de jan a fev contra meta de R$ 200"


def test_sem_historico_ou_sem_meta_nao_ha_indicador() -> None:
    ref = date(2026, 9, 1)
    assert indicador_vendas_meta(ref, {ref: D(10)}, {ref: D(20)}, PADRAO) is None
    assert indicador_vendas_meta(ref, _meses(1, 2, 3, 4, 5, 6), {}, PADRAO) is None


def _mensal(**medidas: list[int]) -> dict[date, dict[str, Decimal]]:
    """Meses a partir de mar/2026, uma lista por medida."""
    n = len(next(iter(medidas.values())))
    return {date(2026, 3 + i, 1): {nome: D(v[i]) for nome, v in medidas.items()} for i in range(n)}


def test_clientes_contra_a_media_dos_6_meses_anteriores() -> None:
    # mar a ago: média 100; set: 85
    mensal = _mensal(clientes=[90, 110, 100, 100, 95, 105, 85])
    ref = date(2026, 9, 1)

    ind = indicador_contra_referencia(CLIENTES, ref, mensal, PADROES["clientes_compraram"])

    assert ind is not None
    mes = ind.periodos.mes
    assert mes.valor.valor == D(85)
    assert mes.status == "critico"  # 85% da média
    assert mes.ponteiro == D(85)
    assert mes.delta is not None
    assert mes.delta.valor == D(-15)
    assert mes.delta_ruim
    assert mes.referencia == "contra a média de 6 meses (mar a ago): 100 clientes"
    # média mensal de mar a set
    assert ind.periodos.ano.valor.valor.quantize(D("0.1")) == D("97.9")
    assert ind.periodos.ano.referencia.startswith("de mar a set, contra a média")
    assert ind.tendencia.rotulos == ["abr-26", "mai-26", "jun-26", "jul-26", "ago-26", "set-26"]
    assert ind.tendencia.referencia == [D(100)] * 6


def test_ticket_e_razao_de_totais_com_delta_em_percentual() -> None:
    # ago: 1000/10 = 100; set: 2100/20 = 105 (não é média de médias)
    mensal = {
        date(2026, 8, 1): {"faturado": D(1000), "pedidos": D(10)},
        date(2026, 9, 1): {"faturado": D(2100), "pedidos": D(20)},
    }
    ind = indicador_contra_referencia(TICKET, date(2026, 9, 1), mensal, PADROES["ticket_pedido"])

    assert ind is not None
    mes = ind.periodos.mes
    assert mes.valor.valor == D(105)
    assert mes.delta is not None
    assert (mes.delta.valor, mes.delta.unidade) == (D(5), "pct")
    assert not mes.delta_ruim
    assert mes.status == "saudavel"
    assert mes.referencia == "contra o mês anterior: R$ 100"
    # ano: 3100 / 30
    assert ind.periodos.ano.valor.valor.quantize(D("0.01")) == D("103.33")


def test_produtos_por_cliente_com_meta_cadastrada() -> None:
    mensal = _mensal(clientes_produtos=[26, 23], clientes=[10, 10])
    f = replace(PADROES["produtos_cliente"], referencia=D("2.6"))

    ind = indicador_contra_referencia(PRODUTOS, date(2026, 4, 1), mensal, f)

    assert ind is not None
    assert ind.periodos.mes.valor.valor == D("2.3")
    assert ind.periodos.mes.referencia == "contra meta de 2,6 produtos"
    assert ind.periodos.mes.status == "critico"  # 88,5% da meta, abaixo de 90%
    assert ind.tendencia.real == [D("2.6"), D("2.3")]


def test_sem_mes_anterior_nem_meta_nao_ha_indicador() -> None:
    mensal = _mensal(clientes=[100])
    assert (
        indicador_contra_referencia(
            CLIENTES, date(2026, 3, 1), mensal, PADROES["clientes_compraram"]
        )
        is None
    )


def test_padroes_usam_o_limite_alem_do_codigo() -> None:
    # decisão de 15/12/2026: o lado bom vem de limite_alem(), não de limites gravados
    assert all(f.atencao_alem is None for f in PADROES.values())
    esperados = {
        "vendas_meta": D(115),
        "clientes_compraram": D(115),
        "ticket_pedido": D("112.5"),
        "produtos_cliente": D(125),
        "cmv": D("-5.4"),
        "margem_ebitda": D(4),
        "despesas_variaveis": D("-2.3"),
        "folha_receita": D("-1.7"),
    }
    for chave, limite in esperados.items():
        assert PADROES[chave].limite_alem() == limite, chave


def _farol_com(monkeypatch: pytest.MonkeyPatch, valor: Any) -> Farol:
    p = Parametro("farol.vendas_meta", valor, date(2026, 1, 1), None)
    monkeypatch.setattr(parametro, "parametros_do_cliente", lambda conn, c: [p])
    return farol(None, uuid4(), "vendas_meta", date(2026, 9, 1))  # type: ignore[arg-type]


def test_parametro_com_critico_alem_aceito_e_ignorado(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="app.farol.parametro"):
        f = _farol_com(monkeypatch, {"atencao": 98, "atencao_alem": 118, "critico_alem": 125})
    # o resto do parâmetro vale (não cai no padrão inteiro)
    assert (f.faixa.atencao, f.atencao_alem) == (D(98), D(118))
    assert f.status_no_arco(D(130)) == "atencao"
    assert "critico_alem ignorado" in caplog.text


def test_parametro_com_chave_desconhecida_cai_no_padrao(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _farol_com(monkeypatch, {"atencao": 98, "outra": 1}) == PADRAO
