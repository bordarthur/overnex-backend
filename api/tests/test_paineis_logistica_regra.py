"""Painel Logística (LOG-01): a regra, sem banco (logistica.montar_conteudo e as contas)."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi import HTTPException

from app.telas.paineis import logistica as lg
from app.telas.paineis.contrato import (
    CartaoDestaques,
    CartaoEtapas,
    CartaoGraficos,
    CartaoLista,
    CartaoOcupacao,
    GraficoCascata,
    GraficoPrazo,
)

REF = date(2026, 10, 12)  # segunda-feira
D = Decimal


def _entrega(
    carga: str,
    pedido: str,
    pedido_em: date,
    saida: date,
    chegada: date,
    *,
    rota: str = "Rota A",
    veiculo: str = "1",
    motorista: str = "M1",
    capacidade: str = "1000",
    peso_carga: str = "900",
    valor: str = "1000",
    peso: str = "500",
    custo: str | None = "700",
    cidade: str = "Fortaleza",
) -> dict[str, Any]:
    return {
        "carga": carga,
        "pedido": pedido,
        "pedido_em": pedido_em,
        "saida": saida,
        "chegada": chegada,
        "capacidade": D(capacidade),
        "veiculo": veiculo,
        "motorista": motorista,
        "rota": rota,
        "cliente": f"C{pedido}",
        "valor_carga": None,
        "peso_carga": D(peso_carga),
        "valor": D(valor),
        "peso": D(peso),
        "custo": None if custo is None else D(custo),
        "cidade": cidade,
        "cliente_nome": f"Cliente {pedido}",
        "bairro": "Centro",
    }


ENTREGAS = [
    # rota A: uma carga a 90%, um pedido em D+1 e outro em D+2
    _entrega("C1", "1", date(2026, 10, 7), date(2026, 10, 8), date(2026, 10, 8)),
    _entrega("C1", "2", date(2026, 10, 6), date(2026, 10, 8), date(2026, 10, 8), valor="800"),
    # rota B: uma carga a 50%, em D+1, noutra cidade
    _entrega(
        "C2",
        "3",
        date(2026, 10, 8),
        date(2026, 10, 9),
        date(2026, 10, 9),
        rota="Rota B",
        veiculo="10",
        motorista="M2",
        capacidade="2000",
        peso_carga="1000",
        valor="2000",
        peso="1000",
        custo="1500",
        cidade="Caucaia",
    ),
    # setembro, antes da janela: entra na média de 3 meses e na margem do mês do custo
    _entrega(
        "C0",
        "0",
        date(2026, 8, 31),
        date(2026, 9, 1),
        date(2026, 9, 1),
        peso_carga="950",
        valor="50000",
        peso="950",
        custo="30000",
    ),
]


def _custos() -> lg.Custos | None:
    """12 meses com receita de 100 mil e 4 mil de custo logístico; setembro com 6 mil."""
    real: dict[date, dict[str, Decimal]] = {}
    folha = []
    for k in range(12):
        m = lg.mes_menos(date(2026, 9, 1), k)
        real[m] = {"100.01.01": D(100000), "130.03.01": D(2000), "130.03.04": D(1000)}
        folha += [
            {"mes": m, "setor": "Logística", "valor": D(1000)},
            {"mes": m, "setor": "Comercial", "valor": D(5000)},
        ]
    real[date(2026, 9, 1)]["130.03.01"] = D(4000)
    return lg.custos_das_linhas(
        real,
        lambda c: sum((v for k, v in c.items() if k.startswith("100")), D(0)),
        folha,
        date(2026, 9, 1),
    )


def _dados() -> lg.DadosLogistica:
    d = lg.dados_das_linhas(
        REF,
        {
            "entregas": ENTREGAS,
            "rotas": [{"codigo": "Rota A", "cidades": "Fortaleza"}],
            "veiculos": [
                {"codigo": "1", "tipo": "VUC", "placa": "AAA1A11"},
                {"codigo": "10", "tipo": "VUC", "placa": "BBB2B22"},
            ],
            "motoristas": [{"codigo": "M1", "nome": "ANA SILVA"}, {"codigo": "M2", "nome": None}],
        },
        frozenset({date(2026, 10, 12)}),
    )
    d.custos = _custos()
    return d


def _cartao(c: lg.Conteudo, id_: str) -> Any:
    return next(x for x in c.cartoes if x.id == id_)


def test_dias_uteis_entre() -> None:
    fer = frozenset({date(2026, 10, 12)})
    sexta, segunda, terca = date(2026, 10, 9), date(2026, 10, 12), date(2026, 10, 13)
    assert lg.dias_uteis_entre(sexta, sexta, fer) == 0
    # o fim de semana e o feriado de segunda não contam
    assert lg.dias_uteis_entre(sexta, segunda, fer) == 0
    assert lg.dias_uteis_entre(sexta, terca, fer) == 1


def test_grupos_do_custo() -> None:
    assert lg.grupo_da_conta("130.03.01") == "veiculos"
    assert lg.grupo_da_conta("130.03.02") == "pessoal"
    assert lg.grupo_da_conta("130.03.04") == "fretes"
    assert lg.grupo_da_conta("130.03.08") == "seguro"
    assert lg.grupo_da_conta("130.01.01") is None
    assert lg.da_logistica("LOGISTICA")
    assert lg.da_logistica("Entregas")
    assert not lg.da_logistica("Comercial")


def test_custo_logistico_soma_as_contas_e_a_folha_da_logistica() -> None:
    c = _custos()
    assert c is not None
    assert c.ref == date(2026, 9, 1)
    # 4 mil + 1 mil das contas 130.03 e 1 mil da folha da Logística (a Comercial fica fora)
    assert c.total(date(2026, 9, 1)) == D(6000)
    assert c.pct(date(2026, 9, 1)) == D(6)
    assert c.pct(date(2026, 8, 1)) == D(4)


def test_rotulos_dos_veiculos_pela_ordem_do_codigo() -> None:
    d = _dados()
    assert d.veiculos["1"].rotulo == "VUC 01"
    assert d.veiculos["10"].rotulo == "VUC 02"
    assert d.motoristas == {"M1": "Ana Silva", "M2": "Motorista M2"}


def test_topo() -> None:
    c = lg.montar_conteudo(_dados(), {})
    topo = {i.rotulo: i for i in c.destaques}
    assert topo["Entregas em 30 dias"].valor.valor == 3  # type: ignore[union-attr]
    # 2 de 3 até D+1
    prazo = topo["Entregues no prazo"]
    assert prazo.valor.valor == D("66.7")  # type: ignore[union-attr]
    assert prazo.status == "critico"
    # cargas a 90% e a 50%: média 70%
    ocupacao = topo["Ocupação da frota"]
    assert ocupacao.valor.valor == D("70.0")  # type: ignore[union-attr]
    assert ocupacao.status == "atencao"
    # setembro 6% contra a média de 12 meses (11 × 4% + 6%) ÷ 12 = 4,17%
    custo = topo["Custo logístico"]
    assert custo.valor.valor == D("6.00")  # type: ignore[union-attr]
    assert custo.status == "atencao"
    assert custo.delta == "+1,8 p.p."
    assert custo.curto == "média 12m 4,2%"
    apoios = {i.rotulo: i for i in c.apoios}
    assert apoios["Viagens"].valor.valor == 2  # type: ignore[union-attr]
    # 6 mil de custo em setembro ÷ 1 entrega no mês
    assert apoios["Custo por entrega"].valor.valor == D("6000.00")  # type: ignore[union-attr]
    assert c.aviso is not None
    assert c.aviso.texto[0].texto == (
        "Entregas, prazo e ocupação: últimos 30 dias, de 13/09 a 12/10. Custos: setembro, "
        "último mês fechado na contabilidade."
    )


def test_cartoes() -> None:
    c = lg.montar_conteudo(_dados(), {})
    assert [x.id for x in c.cartoes] == [
        "prazo-12-meses",
        "onde-prazo",
        "rotas",
        "ocupacao-veiculos",
        "viagens-folga",
        "motoristas",
        "custo-logistico",
        "margem-apos-entrega",
        "o-que-fazer",
    ]
    prazo = _cartao(c, "prazo-12-meses")
    assert isinstance(prazo, CartaoGraficos)
    grafico = prazo.graficos[0].grafico
    assert isinstance(grafico, GraficoPrazo)
    outubro = grafico.pontos[-1]
    assert (outubro.rotulo, outubro.entregas, outubro.parcial) == ("out-26", 3, True)
    assert outubro.valores == [0.0, 67.0, 33.0, 0.0]
    assert outubro.linha == 67.0

    etapas = _cartao(c, "onde-prazo")
    assert isinstance(etapas, CartaoEtapas)
    assert [i.rotulo for i in etapas.itens] == ["Rota A", "Rota B"]
    # o `limite` é a linha do prazo; o corte da lista é o `mostrar_primeiros`
    assert etapas.mostrar_primeiros == 10

    rotas = _cartao(c, "rotas")
    assert isinstance(rotas, CartaoLista)
    b, a = rotas.linhas  # do maior valor entregue: B (2.000) antes de A (1.800)
    assert (b.id, a.id) == ("rota-b", "rota-a")
    # todas as rotas e todos os motoristas; o front mostra os 10 primeiros
    assert rotas.limite == 10
    assert _cartao(c, "motoristas").limite == 10
    assert a.celulas[0].sub == "Fortaleza"
    assert a.chaves == {"farol": "critico"}
    viagem = a.abre.linhas[0]  # type: ignore[union-attr,index]
    assert viagem.celulas[0].valor == "Carga C1"
    assert viagem.celulas[5].valor == "1 de 2"
    pedidos = viagem.abre.linhas  # type: ignore[union-attr]
    assert [p.celulas[2].valor for p in pedidos] == ["D+1", "D+2"]

    ocupacao = _cartao(c, "ocupacao-veiculos")
    assert isinstance(ocupacao, CartaoOcupacao)
    assert [(i.rotulo, i.valor.valor, i.status) for i in ocupacao.itens] == [
        ("VUC 01", D("90.0"), "saudavel"),
        ("VUC 02", D("50.0"), "atencao"),
    ]
    assert ocupacao.limite == 10

    margem = _cartao(c, "margem-apos-entrega")
    cascata = margem.graficos[0].grafico
    assert isinstance(cascata, GraficoCascata)
    # setembro: 50 mil entregues a 30 mil de custo; 6 mil de logística
    assert [(p.rotulo, p.valor) for p in cascata.passos] == [
        ("Margem da carga", D("20000")),
        ("Veículos", D("-4000")),
        ("Pessoal", D("-1000")),
        ("Fretes de terceiros", D("-1000")),
        ("Após entrega", D("14000")),
    ]
    assert isinstance(_cartao(c, "o-que-fazer"), CartaoDestaques)


def test_filtros_recortam_as_entregas() -> None:
    d = _dados()
    c = lg.montar_conteudo(d, {"rota": "rota-b"})
    assert [f.id for f in c.filtros] == ["rota", "veiculo", "motorista", "cidade"]
    assert {i.rotulo: i.valor.valor for i in c.destaques}["Entregas em 30 dias"] == 1  # type: ignore[union-attr]
    veiculos = next(f for f in c.filtros if f.id == "veiculo")
    assert [o.rotulo for o in veiculos.opcoes] == ["Todos", "VUC 01 · AAA1A11", "VUC 02 · BBB2B22"]
    c = lg.montar_conteudo(d, {"cidade": "caucaia", "veiculo": "vuc-02-bbb2b22"})
    assert {i.rotulo: i.valor.valor for i in c.destaques}["Entregas em 30 dias"] == 1  # type: ignore[union-attr]
    # filtro sem entrega nos 30 dias: só o aviso
    c = lg.montar_conteudo(d, {"rota": "rota-a", "cidade": "caucaia"})
    assert c.cartoes == []
    assert c.aviso is not None
    assert c.aviso.texto[0].texto == lg.MSG_SEM_ENTREGAS_FILTRO


@pytest.mark.parametrize(
    "pedido", [{"rota": "rota-z"}, {"motorista": "ninguem"}, {"devolucao": "clientes"}]
)
def test_filtro_fora_da_lista(pedido: dict[str, str]) -> None:
    with pytest.raises(HTTPException) as erro:
        lg.montar_conteudo(_dados(), pedido)
    assert erro.value.status_code == 422


def test_sem_entregas_so_o_aviso() -> None:
    d = lg.dados_das_linhas(REF, {"entregas": []}, frozenset())
    c = lg.montar_conteudo(d, {"devolucao": "motoristas"})
    assert c.cartoes == []
    assert c.aviso is not None
    assert c.aviso.texto[0].texto == lg.MSG_SEM_ENTREGAS
