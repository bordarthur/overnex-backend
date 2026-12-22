"""Painel Logística (LOG-01): a regra, sem banco (logistica.montar_conteudo e as contas)."""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app.telas.moldura import UltimaCarga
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


def _dados(entregas: list[dict[str, Any]] = ENTREGAS) -> lg.DadosLogistica:
    d = lg.dados_das_linhas(
        REF,
        {
            "entregas": entregas,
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
    assert c.aviso.texto[0].texto == "Nenhuma entrega nos últimos 30 dias com esses filtros."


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


# ---------- a janela ancorada na última entrega ----------

# 30 semanas antes: os mesmos dias da semana, com a última chegada em 13/03/2026
SETE_MESES = timedelta(weeks=30)


def _antes(quanto: timedelta) -> list[dict[str, Any]]:
    """As mesmas entregas, `quanto` tempo antes."""
    return [
        e | {campo: e[campo] - quanto for campo in ("pedido_em", "saida", "chegada")}
        for e in ENTREGAS
    ]


def _textos(valor: Any) -> list[str]:
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return [valor] if isinstance(valor, str) else []


def _tudo(c: lg.Conteudo) -> list[str]:
    """Todos os textos da tela."""
    partes = [c.aviso, *c.destaques, *c.apoios, *c.cartoes]
    return [t for p in partes if p is not None for t in _textos(p.model_dump(mode="json"))]


@pytest.mark.parametrize(
    ("chegadas", "fim"),
    [
        ([], REF),
        ([date(2026, 10, 9)], REF),
        # o primeiro dia dos 30 ainda é entrega recente; a véspera, não
        ([date(2026, 9, 13)], REF),
        ([date(2026, 8, 1), date(2026, 9, 12)], date(2026, 9, 12)),
        # a chegada depois da carga não conta
        ([date(2026, 11, 3)], REF),
        ([date(2026, 3, 13), date(2026, 11, 3)], date(2026, 3, 13)),
    ],
)
def test_fim_da_janela(chegadas: list[date], fim: date) -> None:
    assert lg.fim_da_janela(REF, chegadas) == fim


def test_com_entrega_recente_a_janela_termina_na_carga() -> None:
    d = _dados()
    assert (d.ref, d.carga, d.ancorada) == (REF, REF, False)
    textos = _tudo(lg.montar_conteudo(d, {}))
    assert sum("últimos 30 dias" in t.lower() for t in textos) >= 10
    assert [t for t in textos if "/2026" in t or "disponíve" in t] == []


def test_ultima_entrega_ha_sete_meses() -> None:
    d = _dados(_antes(SETE_MESES))
    assert (d.ref, d.carga, d.ancorada) == (date(2026, 3, 13), REF, True)
    assert d.inicio == date(2026, 2, 12)
    c = lg.montar_conteudo(d, {})

    # os mesmos números da janela recente (os mesmos dias da semana), com a comparação dos
    # 3 meses antes da última entrega
    recente = {i.rotulo: i for i in lg.montar_conteudo(_dados(), {}).destaques}
    topo = {i.rotulo: i for i in c.destaques}
    assert list(topo) == list(recente)
    for nome, item in topo.items():
        assert (item.valor, item.delta, item.curto, item.status) == (
            recente[nome].valor,
            recente[nome].delta,
            recente[nome].curto,
            recente[nome].status,
        )
    assert c.aviso is not None
    assert c.aviso.texto[0].texto == (
        "Sem entregas nos 30 dias até 12/10/2026. Entregas, prazo e ocupação mostram as "
        "últimas entregas disponíveis, de 12/02/2026 a 13/03/2026. Custos: setembro de 2026, "
        "último mês fechado na contabilidade."
    )
    apoios = {i.rotulo: i for i in c.apoios}
    assert apoios["Viagens"].curto == "30 dias até 13/03/2026"
    textos = _tudo(c)
    assert [t for t in textos if "últimos 30 dias" in t.lower()] == []
    assert [t for t in textos if "mês em curso" in t] == []

    # o histórico termina no mês da última entrega
    prazo = _cartao(c, "prazo-12-meses").graficos[0].grafico
    assert [(p.rotulo, p.titulo, p.entregas) for p in prazo.pontos] == [
        ("fev-26", "fevereiro de 2026", 1),
        ("mar-26", "março de 2026, até 13/03", 3),
    ]


def test_janela_ancorada_custos_pela_carga() -> None:
    # o custo continua o de setembro; sem as entregas de setembro, não há custo por entrega
    # nem margem do mês
    c = lg.montar_conteudo(_dados(_antes(SETE_MESES)), {})
    assert [x.id for x in c.cartoes if x.id in ("custo-logistico", "margem-apos-entrega")] == [
        "custo-logistico"
    ]
    assert "Custo por entrega" not in {i.rotulo for i in c.apoios}

    # as entregas param no meio do mês do custo: também não (seria o custo do mês inteiro
    # sobre parte das entregas)
    d = _dados([ENTREGAS[-1]])
    assert d.ref == date(2026, 9, 1)
    c = lg.montar_conteudo(d, {})
    assert "Custo por entrega" not in {i.rotulo for i in c.apoios}
    assert "margem-apos-entrega" not in {x.id for x in c.cartoes}


def test_filtros_com_a_janela_ancorada() -> None:
    d = _dados(_antes(SETE_MESES))
    # as opções são as das entregas da janela ancorada
    c = lg.montar_conteudo(d, {"rota": "rota-b"})
    rotas = next(f for f in c.filtros if f.id == "rota")
    assert [o.id for o in rotas.opcoes] == ["todas", "rota-a", "rota-b"]
    assert {i.rotulo: i.valor.valor for i in c.destaques}["Entregas em 30 dias"] == 1  # type: ignore[union-attr]
    # o filtro não muda a janela: a rota A chegou pela última vez em 12/03
    c = lg.montar_conteudo(d, {"rota": "rota-a"})
    assert c.aviso is not None
    assert "de 12/02/2026 a 13/03/2026" in c.aviso.texto[0].texto
    # sem entrega com os filtros: só o aviso, com a data
    c = lg.montar_conteudo(d, {"rota": "rota-a", "cidade": "caucaia"})
    assert c.cartoes == []
    assert c.aviso is not None
    assert c.aviso.texto[0].texto == (
        "Nenhuma entrega nos 30 dias até 13/03/2026 com esses filtros. São as últimas entregas "
        "disponíveis."
    )
    with pytest.raises(HTTPException) as erro:
        lg.montar_conteudo(d, {"rota": "rota-z"})
    assert erro.value.status_code == 422


@pytest.mark.parametrize(
    ("entregas", "fim", "inicio_feriados"),
    [
        (ENTREGAS, REF, date(2025, 10, 25)),
        (_antes(SETE_MESES), date(2026, 3, 13), date(2025, 3, 25)),
        ([], REF, date(2025, 10, 25)),
    ],
    ids=["recente", "sete-meses", "nenhuma"],
)
def test_leitura_numa_ida_com_os_feriados_da_janela(
    monkeypatch: pytest.MonkeyPatch,
    entregas: list[dict[str, Any]],
    fim: date,
    inicio_feriados: date,
) -> None:
    """A âncora vem na mesma ida; os feriados seguem a janela e os custos, a carga."""
    visto: dict[str, Any] = {"idas": 0}

    def em_uma_ida(conn: Any, consultas: Any) -> dict[str, Any]:
        visto["idas"] += 1
        return {"entregas": entregas}

    def feriados(conn: Any, cliente: Any, inicio: date, ate: date) -> set[date]:
        visto["feriados"] = (inicio, ate)
        return {date(2026, 1, 1)}

    def ler_custos(ctx: Any, ref: date, folha: Any) -> None:
        visto["custos"] = ref

    monkeypatch.setattr(lg, "_de_entregas", lambda *a: ["f_entregas"])
    monkeypatch.setattr(lg, "_consulta_entregas", lambda *a: ("", {}))
    monkeypatch.setattr(lg, "_consulta_cadastro", lambda *a: None)
    monkeypatch.setattr(lg, "_consulta_folha", lambda *a: None)
    monkeypatch.setattr(lg, "em_uma_ida", em_uma_ida)
    monkeypatch.setattr(lg, "feriados", feriados)
    monkeypatch.setattr(lg, "ler_custos", ler_custos)
    ctx: Any = SimpleNamespace(sessao=SimpleNamespace(conn=None), cliente_id=None)

    d = lg.ler_dados(ctx, UltimaCarga(data_snapshot=REF, fim=None))

    assert d is not None
    assert d.ref == fim
    assert d.feriados == {date(2026, 1, 1)}
    assert visto == {
        "idas": 1,
        "feriados": (inicio_feriados, fim + timedelta(days=7)),
        "custos": REF,
    }
