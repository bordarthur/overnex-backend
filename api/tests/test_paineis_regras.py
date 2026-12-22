"""Regras dos painéis comerciais — sem banco.

As leituras (fontes, vendas, metas, vendedores…) são trocadas por dados fictícios; o resto
(contas, textos, cartões e o contrato) roda de verdade.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.core.db import Sessao
from app.farol.parametro import PADROES
from app.seguranca.acesso import ContextoConsolidado
from app.seguranca.auth import UsuarioToken
from app.telas.calendario import feriados_nacionais, ultimo_dia_do_mes
from app.telas.moldura import UltimaCarga
from app.telas.paineis import base, clientes, equipe, vendas
from app.telas.paineis.contrato import PainelPayload
from app.telas.regras_m38 import REGRA_CL_DIA_SEMANA, status_dia_semana
from app.telas.visao_geral.contra_referencia import rotulos_meses
from app.telas.visao_geral.vendas import TabelaDoCliente

D = Decimal
CARGA = UltimaCarga(data_snapshot=date(2026, 10, 13), fim=None)
OUTUBRO = date(2026, 10, 1)
ULTIMA_VENDA = date(2026, 10, 9)
SETEMBRO_20 = date(2026, 9, 20)


def _ctx() -> ContextoConsolidado:
    sessao = Sessao(conn=object(), usuario=UsuarioToken(id_autenticacao=UUID(int=1)))  # type: ignore[arg-type]
    return ContextoConsolidado(
        sessao=sessao,
        usuario_id=UUID(int=2),
        cliente_id=UUID(int=3),
        unidades=None,
        empresas=(UUID(int=4),),
        papel="gestor",
        codigo_tela="COM-01",
        ve_dado_nominal=True,
    )


def _tabela(nome: str, papeis: dict[str, str]) -> TabelaDoCliente:
    return TabelaDoCliente(nome, papeis, frozenset(), frozenset(papeis.values()))


FONTES = base.Fontes(
    vendas=[
        _tabela(
            "f_vendas",
            {
                "data": "en_dataemissao",
                "valor": "en_valortotal",
                "custo": "en_custototal",
                "pedido": "en_numpedido",
                "cliente": "en_codigocliente",
                "produto": "en_codigoproduto",
                "vendedor": "en_codigovendedor",
                "linha": "it_grupo",
                "quantidade": "en_quantidade",
            },
        )
    ],
    metas=[_tabela("f_metas_comercial", dict(base.COLUNAS_METAS_PAINEL))],
    vendedores=[_tabela("d_vendedor", dict(base.COLUNAS_VENDEDOR))],
    produtos=[_tabela("d_bitem", dict(base.COLUNAS_PRODUTO))],
    receber=[_tabela("f_receitas", dict(base.COLUNAS_RECEBER_PAINEL))],
)

VENDEDORES = {
    "1": base.Vendedor("1", "ANA RIBEIRO", "ATACADO", "Paula"),
    "2": base.Vendedor("2", "BRUNO LIMA", "Varejo", "Marcos"),
    "3": base.Vendedor("3", "ELISA ROCHA", "Varejo", "Marcos"),
    "4": base.Vendedor("4", "DIEGO ALVES", "Varejo", "Marcos"),
}


def _meses(n: int) -> list[date]:
    return base.meses_antes(OUTUBRO, n)


def _metas() -> base.Metas:
    valor: dict[tuple[date, str | None], Decimal] = {}
    clientes_: dict[tuple[date, str | None], Decimal] = {}
    for m in [*_meses(24), OUTUBRO]:
        for codigo, meta in (("1", 1000), ("2", 800), ("3", 600), ("4", 700)):
            valor[(m, codigo)] = D(meta)
            clientes_[(m, codigo)] = D(10)
    return base.Metas(valor=valor, clientes=clientes_)


def _feriados(_conn: Any, _cliente: Any, inicio: date, fim: date) -> set[date]:
    todos = set().union(*(feriados_nacionais(a) for a in range(inicio.year, fim.year + 1)))
    return {d for d in todos if inicio <= d <= fim}


@pytest.fixture
def leituras(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """Troca as leituras do banco nos três módulos; guarda os argumentos de ler_dados."""
    # resumo por vendedor que a leitura inicial devolve (os testes da Equipe trocam)
    chamadas: dict[str, Any] = {"resumo": {}}
    panorama = base.Panorama(mes=OUTUBRO, ultimo_dia=ULTIMA_VENDA, linhas=["BOVINOS", "Aves"])

    def ler_inicio(conn: Any, ctx: Any, f: Any, mes: Any, **_: Any) -> base.InicioPainel:
        return base.InicioPainel(panorama, VENDEDORES, _metas(), chamadas["resumo"])

    for modulo in (vendas, equipe, clientes):
        monkeypatch.setattr(modulo, "fontes", lambda conn, ctx: FONTES)
        monkeypatch.setattr(modulo, "ler_inicio", ler_inicio)
        monkeypatch.setattr(modulo, "feriados", _feriados)
    monkeypatch.setattr(equipe, "farol", lambda conn, c, indicador, ref: PADROES[indicador])
    monkeypatch.setattr(base, "feriados", _feriados)
    monkeypatch.setattr(clientes, "_parametro", lambda conn, ctx, chave, mes: None)
    # o parâmetro dos códigos fora da equipe (os testes que o usam trocam)
    monkeypatch.setattr(equipe, "_parametro", lambda conn, ctx, chave, data: chamadas.get(chave))
    return chamadas


def _payload(tela: Any, conteudo: base.Conteudo) -> dict[str, Any]:
    """Monta o payload como a rota (o contrato valida) e devolve o JSON."""
    p = PainelPayload(
        tela=tela,
        versao_contrato="1.0",
        cliente={"nome": "X", "sigla": "X", "logo_url": None},  # type: ignore[arg-type]
        dados_ate=CARGA.data_snapshot,
        atualizado_em=None,
        filtros=conteudo.filtros,
        destaques=conteudo.destaques,
        kpis=conteudo.kpis,
        apoios=conteudo.apoios,
        cartoes=conteudo.cartoes,
    )
    return PainelPayload.model_validate(p.model_dump()).model_dump(
        mode="json", by_alias=True, exclude_defaults=True
    )


# ---------- filtros ----------


def test_rotulos_de_mes_com_o_ano_so_quando_cruzam_anos() -> None:
    cruza = [date(2025, 11, 1), date(2025, 12, 1), date(2026, 1, 1)]
    assert rotulos_meses(cruza) == ["nov-25", "dez-25", "jan-26"]
    assert rotulos_meses([date(2026, 5, 1), date(2026, 6, 1)]) == ["mai", "jun"]
    assert rotulos_meses([]) == []


def test_opcoes_juntam_grafias_e_tem_o_padrao() -> None:
    o = base.opcoes("canal", "Canal", ["ATACADO", "Atacado ", "Televendas", None, ""])
    assert o.filtro.padrao == "todos"
    assert [(x.id, x.rotulo) for x in o.filtro.opcoes] == [
        ("todos", "Todos"),
        ("atacado", "Atacado"),
        ("televendas", "Televendas"),
    ]
    assert o.valores["atacado"] == ("ATACADO", "Atacado ")
    assert base.slug("Suínos e Aves") == "suinos-e-aves"


def test_escolher_padrao_valido_e_invalido() -> None:
    o = base.opcoes("linha", "Linha", ["Bovinos"], todas=True)
    assert base.escolher(o, None) is None
    assert base.escolher(o, "todas") is None
    assert base.escolher(o, "bovinos") == ("Bovinos",)
    for invalido in ("suinos", "todos"):
        with pytest.raises(HTTPException) as erro:
            base.escolher(o, invalido)
        assert erro.value.status_code == 422
        assert erro.value.detail == "Filtro inválido."
    # filtro que a tela não tem
    with pytest.raises(HTTPException):
        base.escolher(None, "x")


# ---------- regras puras ----------


def test_em_queda_conta_os_meses_seguidos() -> None:
    assert equipe.em_queda([D(96), D(92), D(88), D(85), D(81), D(78)]) == 5
    assert equipe.em_queda([D(90), D(95), D(93)]) == 1
    assert equipe.em_queda([D(90), None, D(80)]) == 0
    assert equipe.em_queda([D(80), D(90)]) == 0


def test_historico_usa_a_tabela_nos_meses_dela_e_o_resumo_antes() -> None:
    tabela = {(date(2026, 9, 1), "1"): D(10)}
    resumo = {(date(2026, 9, 1), "1"): D(99), (date(2026, 8, 1), "1"): D(7)}
    assert equipe.historico(tabela, resumo) == {
        (date(2026, 9, 1), "1"): D(10),
        (date(2026, 8, 1), "1"): D(7),
    }


def test_curva_de_rampa_media_dos_melhores_nos_primeiros_meses() -> None:
    inicio = date(2024, 1, 1)
    primeiros = {
        "a": date(2025, 1, 1),
        "b": date(2025, 3, 1),
        "velho": inicio,
        "novo": date(2026, 8, 1),
    }
    # "a" rende 50, 60… nos primeiros meses; "b", 70, 80…; os dois com 100 nos últimos 6
    rampa = {"a": [50, 60, 70, 80, 90, 100], "b": [70, 80, 90, 100, 110, 120]}

    def atingimento(m: date, v: str) -> Decimal | None:
        if v in rampa:
            k = equipe.meses_de_casa(primeiros[v], m) - 1
            if 0 <= k < 6:
                return D(rampa[v][k])
            return D(100)
        return D(100)

    curva = equipe.curva_de_rampa(
        ["a", "b", "velho", "novo"], OUTUBRO, primeiros, inicio, atingimento
    )
    # "velho" já vendia no início dos dados; "novo" ainda está na rampa
    assert curva == [D(60), D(70), D(80), D(90), D(100), D(110)]
    assert equipe.curva_de_rampa(["a"], OUTUBRO, primeiros, inicio, atingimento) is None


def _produto(
    codigo: str, valor: int, custo: int, recente: int | None = None, ultima: date | None = None
) -> clientes.Produto:
    r = D(valor) if recente is None else D(recente)
    serie = {m: D(valor) / 12 for m in _meses(12)}
    return clientes.Produto(
        codigo, codigo, "Bovinos", D(valor), D(custo), r, D(valor), serie, ultima or SETEMBRO_20
    )


def test_curva_abc() -> None:
    produtos = [
        _produto("p1", 700, 600),
        _produto("p2", 150, 90),
        _produto("p3", 100, 70),
        _produto("p4", 30, 10),
        _produto("p5", 20, 5),
    ]
    curva = clientes.curva_abc(produtos)
    assert curva is not None
    # p1 começa em 0%; p2 em 70%: ainda A; p3 em 85%: B; p4 em 95%: C
    assert [i.classe for i in curva] == ["A", "A", "B", "C", "C"]
    assert [i.rank for i in curva] == [1, 2, 3, 4, 5]
    assert curva[-1].acumulado == 100
    cv = clientes.curvas(curva)
    # inteiros que somam 100 em cada linha
    for coluna in (cv.pct_itens, cv.pct_receita, cv.pct_margem):
        assert coluna is not None
        assert sum(coluna.values()) == 100
    assert cv.pct_itens == {"A": 40, "B": 20, "C": 40}


def test_faixas_de_ticket() -> None:
    assert clientes.rotulos_faixas([D(1500), D(3000), D(6000)]) == [
        "Até R$ 1.500",
        "R$ 1.500 a 3 mil",
        "R$ 3 a 6 mil",
        "Acima de R$ 6 mil",
    ]
    assert clientes.rotulos_faixas([D(500), D(2000), D(5000), D(10000)]) == [
        "Até R$ 500",
        "R$ 500 a 2 mil",
        "R$ 2 a 5 mil",
        "R$ 5 a 10 mil",
        "Acima de R$ 10 mil",
    ]
    assert clientes.rotulos_faixas([D(40), D(80), D(160)])[0] == "Até R$ 40"
    assert clientes.limites_faixas({"limites": [100, 1000]}) == [D(100), D(1000)]
    # sem o parâmetro, fora de ordem ou inválido: as faixas saem do ticket médio
    assert clientes.limites_faixas(None) is None
    assert clientes.limites_faixas({"limites": [1000, 100]}) is None
    assert clientes.limites_faixas("x") is None


# ---------- Vendas ----------

# venda de cada dia útil nos meses anteriores, por dia da semana (segunda a sexta)
VENDA_SEMANA = (D(180), D(170), D(150), D(160), D(170))


def _uteis(mes: date, ate: date | None = None) -> list[date]:
    fim = ate or ultimo_dia_do_mes(mes)
    fer = _feriados(None, None, mes, fim)
    d, dias = mes, []
    while d <= fim:
        if d.weekday() < 5 and d not in fer:
            dias.append(d)
        d += timedelta(days=1)
    return dias


def _dias_uteis_ate(dia: date) -> list[date]:
    return _uteis(OUTUBRO, dia)


def _dados_vendas() -> vendas.DadosVendas:
    dados = vendas.DadosVendas()
    for m in _meses(12):
        for d in _uteis(m):
            v = VENDA_SEMANA[d.weekday()]
            dados.dias[d] = vendas.DiaVendas(v, v * D("0.7"), D(5), 4, 3)
        total = sum(
            (x.valor for dia, x in dados.dias.items() if dia >= m and dia.month == m.month), D(0)
        )
        pedidos = sum(
            x.pedidos for dia, x in dados.dias.items() if dia >= m and dia.month == m.month
        )
        dados.meses[m] = vendas.MesVendas(total, total * D("0.7"), D(90), pedidos, 30)
        dados.linhas[(m, "BOVINOS")] = (D(2000), D(1500))
        dados.linhas[(m, "Aves")] = (D(1000), D(600))
    for i, dia in enumerate(_dias_uteis_ate(ULTIMA_VENDA)):
        v = D(100 + 10 * i)
        dados.dias[dia] = vendas.DiaVendas(v, v * D("0.7"), D(5), 4, 3)
        dados.produtos[dia] = [
            vendas.ProdutoDoDia("Picanha", D(12), v * D("0.4")),
            vendas.ProdutoDoDia("Alcatra", D(8), v * D("0.3")),
        ]
    total = sum((x.valor for dia, x in dados.dias.items() if dia >= OUTUBRO), D(0))
    dados.meses[OUTUBRO] = vendas.MesVendas(total, total * D("0.7"), D(30), 28, 20)
    dados.linhas[(OUTUBRO, "BOVINOS")] = (total * D("0.6"), total * D("0.5"))
    dados.linhas[(OUTUBRO, "Aves")] = (total * D("0.4"), total * D("0.2"))
    dados.por_vendedor = {"1": total * D("0.5"), "2": total * D("0.3"), "3": total * D("0.2")}
    # mês anterior: 30 clientes, metade até o 7º dia útil
    dados.novos_anterior = {date(2026, 9, 2): 15, date(2026, 9, 25): 15}
    return dados


def _ler(monkeypatch: pytest.MonkeyPatch, leituras: dict[str, Any]) -> vendas.DadosVendas:
    dados = _dados_vendas()

    def ler_dados(conn: Any, ctx: Any, f: Any, mes: date, vend: Any, linhas: Any) -> Any:
        leituras["vendas"] = (mes, vend, linhas)
        return dados

    monkeypatch.setattr(vendas, "ler_dados", ler_dados)
    return dados


IDS_VENDAS = [
    "andamento",
    "fatores",
    "ritmo",
    "outros-meses",
    "linhas",
    "canais",
    "doze-meses",
    "participacao",
]


def test_vendas_abaixo_da_meta_monta_os_cartoes_do_padrao(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    dados = _ler(monkeypatch, leituras)
    corpo = _payload("vendas", vendas.montar(_ctx(), None, CARGA, {}))

    assert leituras["vendas"] == (OUTUBRO, None, None)
    total = dados.meses[OUTUBRO].valor  # 910 em 7 dias úteis
    du_mes = len(_uteis(OUTUBRO))
    projecao = total / 7 * du_mes
    meta = D(3100)
    assert [d["rotulo"] for d in corpo["destaques"]] == [
        "Vendido até 09/10",
        "Meta do mês",
        "Projeção do mês",
        "Nova meta diária",
    ]
    assert all(d["padrao"] == "vgx" for d in corpo["destaques"] + corpo["apoios"])
    vendido, meta_mes, proj, nova = corpo["destaques"]
    assert vendido["valor"] == {"valor": float(total), "unidade": "brl", "compacto": False}
    assert vendido["curto"].startswith("meta até hoje R$ ")
    assert vendido["deltaRuim"] is True
    assert len(vendido["tendencia"]["real"]) == 6
    assert meta_mes["progresso"]["max"] == pytest.approx(3410)
    assert "status" not in meta_mes
    assert proj["valor"]["valor"] == pytest.approx(float(projecao), abs=0.01)
    assert proj["status"] == "critico"
    assert proj["delta"].startswith("−")
    assert nova["curto"].startswith("hoje vende R$ ")
    assert [a["rotulo"] for a in corpo["apoios"]] == [
        "Pedidos",
        "Ticket por pedido",
        "Margem bruta",
        "Pedidos por cliente",
    ]

    assert [c["id"] for c in corpo["cartoes"]] == IDS_VENDAS
    assert [c["tipo"] for c in corpo["cartoes"]] == [f"vd-{i}" for i in IDS_VENDAS]
    cartoes = {c["id"]: c for c in corpo["cartoes"]}

    andamento = cartoes["andamento"]
    visao = andamento["visoes"][0]
    assert [t["estilo"] for t in visao["regua"]["trechos"]] == ["real", "proj", "falta"]
    assert visao["regua"]["fim"] == "Supermeta R$ 3 mil"
    ac = visao["acumulado"]
    assert len(ac["meta"]) == len(andamento["dias"]) == 31
    assert ac["meta"][-1] == 3100
    assert ac["supermeta"][-1] == 3410
    assert ac["hoje"] == 8
    assert ac["realizado"][8] == float(total)
    assert ac["realizado"][9] is None
    assert ac["previsto"][:8] == [None] * 8
    assert ac["previsto"][-1] == pytest.approx(float(projecao), abs=1)
    assert ac["necessario"][-1] == 3100
    assert andamento["dias"][11]["titulo"] == "12/10 · seg · feriado"
    assert andamento["dias"][2]["titulo"] == "03/10 · sáb · sem venda"

    ritmo = cartoes["ritmo"]
    passados = [d for d in ritmo["dias"] if not d.get("futuro")]
    futuros = [d for d in ritmo["dias"] if d.get("futuro")]
    assert len(passados) == 7
    assert len(futuros) == du_mes - 7
    assert sum(d["meta"] for d in ritmo["dias"]) == pytest.approx(3100, abs=len(ritmo["dias"]))
    # a nova meta dos dias que faltam soma o que falta
    assert sum(d["valor"] for d in futuros) == pytest.approx(float(meta - total), abs=len(futuros))
    assert ritmo["subiu"] is True
    assert all(d["subiu"] for d in futuros)
    assert futuros[0]["marca"] == "pós-feriado"
    assert futuros[0]["titulo"] == "13/10 · ter · pós-feriado · falta vender"
    assert [d["marca"] for d in futuros[-2:]] == ["fim do mês", "fim do mês"]
    detalhe = passados[0]["detalhe"]
    assert detalhe["titulo"] == "Quinta, 01/10"
    assert [n["rotulo"] for n in detalhe["numeros"]] == [
        "Vendido",
        "Meta do dia",
        "Pedidos",
        "Clientes",
        "Ticket por pedido",
    ]
    assert detalhe["itens"]["linhas"][0][0] == "Picanha"

    outros = cartoes["outros-meses"]
    assert [m["id"] for m in outros["modos"]] == ["uteis", "corridos"]
    uteis = outros["modos"][0]
    assert uteis["tituloAte"] == "Até o 7º dia útil"
    assert len(uteis["meses"]) == 12
    # os meses anteriores fecharam acima da meta (3.400 e tanto contra 3.100)
    assert all(m["bateu"] for m in uteis["meses"])
    assert uteis["atual"]["atual"] is True
    assert uteis["falta"] == float(meta - total)

    fatores = cartoes["fatores"]
    assert fatores["titulo"] == "Por que a meta escorrega"
    assert [f["nome"] for f in fatores["fatores"]] == [
        "Clientes que compram no mês",
        "Pedidos por cliente",
        "Ticket por pedido",
    ]
    assert fatores["equacao"] == "Faturamento = clientes × pedidos por cliente × ticket"

    linhas = cartoes["linhas"]
    assert [ln["nome"] for ln in linhas["linhas"]] == ["Bovinos", "Aves"]
    assert linhas["linhas"][0]["part"] == 60
    assert linhas["total"]["part"] == 100
    assert linhas["total"]["difPart"] is None

    doze = cartoes["doze-meses"]
    assert len(doze["vendas"]["meses"]) == 13
    assert doze["vendas"]["meses"][-1]["projecao"] is True

    part = cartoes["participacao"]
    assert [s["nome"] for s in part["series"]] == ["Bovinos", "Aves"]
    for i in range(len(part["rotulos"])):
        assert sum(s["valores"][i] for s in part["series"]) == 100


def test_vendas_acima_da_meta_no_canal(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ler(monkeypatch, leituras)
    corpo = _payload("vendas", vendas.montar(_ctx(), None, CARGA, {"canal": "varejo"}))

    # canal varejo → os vendedores do varejo; meta 800 + 600 + 700 = 2.100, abaixo da projeção
    _mes, vend, linhas = leituras["vendas"]
    assert sorted(vend) == ["2", "3", "4"]
    assert linhas is None
    assert [f["id"] for f in corpo["filtros"]] == ["canal", "linha"]
    cartoes = {c["id"]: c for c in corpo["cartoes"]}
    visao = cartoes["andamento"]["visoes"][0]
    assert "falta" not in {t["estilo"] for t in visao["regua"]["trechos"]}
    assert visao["acumulado"]["necessario"] is None
    ritmo = cartoes["ritmo"]
    assert ritmo["subiu"] is False
    assert ritmo["rotulos"]["necessario"].endswith("(a meta não baixa)")
    futuros = [d for d in ritmo["dias"] if d.get("futuro")]
    # a meta não baixa: a nova meta é a própria meta do dia
    assert all(d["valor"] == d["meta"] for d in futuros)
    assert [i["nome"] for i in cartoes["canais"]["itens"]] == ["Varejo"]
    assert corpo["destaques"][2]["status"] == "saudavel"


def test_vendas_com_filtro_de_linha_tira_a_meta(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ler(monkeypatch, leituras)
    corpo = _payload("vendas", vendas.montar(_ctx(), None, CARGA, {"linha": "bovinos"}))

    # sem meta: os cartões contra a meta saem; o topo compara com a média de 12 meses
    assert corpo["cartoes"] == []
    assert [d["rotulo"] for d in corpo["destaques"]] == ["Vendido até 09/10", "Projeção do mês"]
    assert corpo["destaques"][0]["curto"].startswith("média R$ ")


def test_vendas_filtro_invalido_422(leituras: dict[str, Any]) -> None:
    with pytest.raises(HTTPException) as erro:
        vendas.montar(_ctx(), None, CARGA, {"linha": "suinos"})
    assert erro.value.status_code == 422


def test_vendas_mes_fechado_sem_projecao(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _ler(monkeypatch, leituras)
    novembro = UltimaCarga(data_snapshot=date(2026, 11, 20), fim=None)
    corpo = _payload("vendas", vendas.montar(_ctx(), OUTUBRO, novembro, {}))

    assert [d["rotulo"] for d in corpo["destaques"]] == ["Vendido em outubro", "Meta do mês"]
    ids = [c["id"] for c in corpo["cartoes"]]
    assert "outros-meses" not in ids
    andamento = corpo["cartoes"][0]
    assert [t["estilo"] for t in andamento["visoes"][0]["regua"]["trechos"]] == ["real", "falta"]
    assert andamento["visoes"][0]["regua"]["trechos"][1]["rotulo"] == "Abaixo da meta"
    ritmo = next(c for c in corpo["cartoes"] if c["id"] == "ritmo")
    assert not any(d.get("futuro") for d in ritmo["dias"])


def test_dias_corridos_no_dia_31_cai_no_fim_do_mes_mais_curto() -> None:
    # última venda em 31/10: fevereiro e setembro param no último dia deles
    dados = _dados_vendas()
    mp = base.MesPainel(
        mes=OUTUBRO,
        ultimo_dia=date(2026, 10, 31),
        fechado=False,
        feriados=frozenset(),
        du_mes=21,
        du_passados=20,
    )
    c = vendas.Calculo(
        mp=mp, atual=dados.meses[OUTUBRO], dados=dados, metas=_metas(), escolhidos=None
    )

    fevereiro = c.no_ponto(date(2026, 2, 1), True)
    setembro = c.no_ponto(date(2026, 9, 1), True)
    agosto = c.no_ponto(date(2026, 8, 1), True)
    assert fevereiro is not None
    assert fevereiro.ponto == date(2026, 2, 28)
    assert fevereiro.dias_resto == 0
    assert setembro is not None
    assert setembro.ponto == date(2026, 9, 30)
    assert agosto is not None
    assert agosto.ponto == date(2026, 8, 31)


def test_meta_do_dia_soma_a_meta_e_pesa_o_pos_feriado() -> None:
    uteis = _uteis(OUTUBRO)
    fer = frozenset(_feriados(None, None, OUTUBRO, date(2026, 10, 31)))
    metas = vendas.metas_do_dia(D(2100), uteis, {}, fer)
    assert sum(metas.values()) == pytest.approx(D(2100))
    # sem peso de semana: o dia depois do feriado (13/10) vale 12% mais que um dia comum, e os
    # dois últimos dias úteis, 6% mais
    comum = metas[date(2026, 10, 14)]
    assert metas[date(2026, 10, 13)] / comum == pytest.approx(D("1.12"))
    assert metas[date(2026, 10, 30)] / comum == pytest.approx(D("1.06"))
    # com peso: segunda (1,2) contra quarta (0,8)
    pesado = vendas.metas_do_dia(D(2100), uteis, {0: D("1.2"), 2: D("0.8")}, fer)
    assert pesado[date(2026, 10, 5)] / pesado[date(2026, 10, 7)] == pytest.approx(D("1.5"))


def test_pesos_da_semana_pela_venda_media() -> None:
    dados = _dados_vendas()
    pesos = vendas.pesos_da_semana(
        dados.dias, _meses(3), lambda d: d.weekday() < 5 and d not in feriados_nacionais(2026)
    )
    media = sum(VENDA_SEMANA, D(0)) / 5
    assert pesos[0] == pytest.approx(VENDA_SEMANA[0] / media, rel=D("0.02"))
    assert pesos[2] < 1 < pesos[0]


def test_percentuais_inteiros_somam_cem() -> None:
    assert vendas.inteiros_que_somam_cem([D(1), D(1), D(1)]) == [D(34), D(33), D(33)]
    assert sum(vendas.inteiros_que_somam_cem([D("33.4"), D("33.3"), D("33.3")])) == 100
    assert vendas.inteiros_que_somam_cem([D(0), D(0)]) == [D(0), D(0)]


def test_barra_contra_a_meta_decide_pelo_inteiro_que_aparece() -> None:
    # 99,5% aparece como 100%: azul; 99,4%, 99%: laranja
    assert vendas.bateu(D("99.5")) == "saudavel"
    assert vendas.bateu(D("99.4")) == "atencao"


def test_mes_painel_conta_o_dia_com_venda_menos_o_domingo(leituras: dict[str, Any]) -> None:
    novembro = date(2026, 11, 1)
    # venda no domingo 01/11, em Finados (02/11) e em 03/11
    dias_venda = frozenset({novembro, date(2026, 11, 2), date(2026, 11, 3)})
    sem = base.mes_painel(None, _ctx(), novembro, date(2026, 11, 3), False)  # type: ignore[arg-type]
    com = base.mes_painel(None, _ctx(), novembro, date(2026, 11, 3), False, dias_venda)  # type: ignore[arg-type]

    assert (sem.du_passados, sem.du_mes) == (1, 19)
    # Finados com venda conta; o domingo, não
    assert (com.du_passados, com.du_mes) == (2, 20)
    assert com.util(date(2026, 11, 2))
    assert not com.util(novembro)


def test_corte_anterior_conta_o_sabado_com_venda(leituras: dict[str, Any]) -> None:
    # sábado 05/09 com venda: o 7º dia útil de setembro passa de 10/09 para 09/09
    mp = base.mes_painel(
        None,  # type: ignore[arg-type]
        _ctx(),
        OUTUBRO,
        ULTIMA_VENDA,
        False,
        frozenset({date(2026, 9, 5)}),
    )
    assert mp.du_passados == 7
    assert vendas.corte_anterior(None, _ctx(), mp) == date(2026, 9, 9)  # type: ignore[arg-type]


def test_corte_anterior_conta_os_dias_uteis_com_feriado(leituras: dict[str, Any]) -> None:
    mp = base.mes_painel(None, _ctx(), OUTUBRO, ULTIMA_VENDA, False)  # type: ignore[arg-type]
    # 7 dias úteis até 09/10; setembro: 1, 2, 3, 4, (7 feriado), 8, 9, 10
    assert mp.du_passados == 7
    assert vendas.corte_anterior(None, _ctx(), mp) == date(2026, 9, 10)  # type: ignore[arg-type]


# ---------- Equipe ----------


def _dados_equipe() -> equipe.DadosEquipe:
    d = equipe.DadosEquipe(mes_tela=OUTUBRO)
    for codigo, valor, clientes_ in (("1", 500, 8), ("2", 250, 6), ("3", 300, 9), ("4", 200, 4)):
        d.mes[codigo] = equipe.DoMes(D(valor), D(valor) * D("0.7"), clientes_)
        d.mensal[(OUTUBRO, codigo)] = D(valor)
        for k, m in enumerate(_meses(12)):
            d.mensal[(m, codigo)] = D(valor * 2 - 10 * k * (codigo == "4"))
    d.mes["99"] = equipe.DoMes(D(50), D(30), 1)
    d.equipe_mensal = {m: equipe.DoMes(D(2400), D(1700), 30) for m in _meses(5)}
    d.equipe_mensal[OUTUBRO] = equipe.DoMes(D(1250), D(875), 25)
    d.novos_anterior = {date(2026, 9, 2): 10, date(2026, 9, 28): 10}
    return d


def test_equipe_monta_o_painel(leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    def ler_dados(conn: Any, ctx: Any, f: Any, mes: date, vend: Any, time: Any) -> Any:
        leituras["equipe"] = (vend, time)
        return _dados_equipe()

    # "3" começou em maio de 2026 (novo, 6º mês); os outros vendem desde o início dos dados
    resumo = {(m, c): D(1500) for m in _meses(24) for c in ("1", "2", "4")}
    resumo |= {(m, "3"): D(400) for m in _meses(5)}
    monkeypatch.setattr(equipe, "ler_dados", ler_dados)
    leituras["resumo"] = resumo
    monkeypatch.setattr(
        equipe,
        "ler_carteiras",
        lambda *a: {"1": equipe.Carteira(D(1000), D(28)), "4": equipe.Carteira(D(5000), None)},
    )
    corpo = _payload(
        "equipe-comercial", equipe.montar(_ctx(), None, CARGA, {"supervisor": "marcos"})
    )

    vend, time = leituras["equipe"]
    assert sorted(vend) == ["2", "3", "4"]
    assert time == ["2", "3", "4"]
    assert [f["id"] for f in corpo["filtros"]] == ["canal", "supervisor"]
    ritmo = corpo["destaques"][0]
    assert ritmo["padrao"] == "vgx"
    assert ritmo["rotulo"] == "No ritmo da meta"
    assert ritmo["explicacao"].startswith("Quantos vendedores projetam fechar o mês")
    assert ritmo["regra"].startswith("Saudável com todos")
    # 6 meses, o último é o da tela; a referência é a equipe com meta de cada mês
    assert ritmo["tendencia"]["rotulos"][-1] == "out-26"
    assert len(ritmo["tendencia"]["real"]) == 6
    assert ritmo["tendencia"]["referencia"][-1] == 3
    assert corpo["destaques"][1]["tendencia"]["referencia"] == [100] * 6
    assert corpo["kpis"] == []
    # apoios: sem status, com a explicação e a tendência
    apoios = {a["rotulo"]: a for a in corpo["apoios"]}
    assert "status" not in apoios["Clientes atendidos"]
    assert apoios["Clientes atendidos"]["tendencia"]["real"] == [30] * 5 + [25]
    vencido = apoios["Vencido nas carteiras"]["tendencia"]["real"]
    assert vencido[-1] == 5000
    ids = [c["id"] for c in corpo["cartoes"]]
    assert ids[0] == "destaques-mes"
    destaques_mes = corpo["cartoes"][0]
    assert destaques_mes["tipo"] == "eq-destaques"
    assert all(i["rotulo"].startswith(("Destaque · ", "Atenção! ")) for i in destaques_mes["itens"])
    assert "subtitulo" not in destaques_mes
    # sem o "Mapa de produtividade" (saiu em 22/12/2026); só um vendedor novo, sem curva: sem rampa
    assert ids == ["destaques-mes", "ranking", "atingimento-6-meses", "report-equipe"]
    ranking = next(c for c in corpo["cartoes"] if c["id"] == "ranking")
    assert next(i["nome"] for i in ranking["itens"]) == "Elisa Rocha"
    elisa = ranking["itens"][0]
    assert elisa["detalhe"] == "Varejo · novo, 6º mês"
    # sem a rampa ao lado, o ranking ocupa a linha inteira
    assert ranking["largura"] == (8 if "rampa" in ids else 12)
    # todos os vendedores, do maior atingimento para o menor; o front mostra os 10 primeiros
    assert ranking["limite"] == 10
    report = next(c for c in corpo["cartoes"] if c["id"] == "report-equipe")
    assert report["tipo"] == "eq-indicadores"
    assert report["limite"] == 10
    rotulos = [c["rotulo"] for c in report["colunas"]]
    assert "% da meta" in rotulos
    # cada grupo começa no vendedor e cobre as outras colunas uma vez
    grupos = {g["id"]: g["colunas"] for g in report["grupos"]}
    assert list(grupos) == ["vendas", "ritmo", "clientes", "margem"]
    assert all(cols[0] == 0 for cols in grupos.values())
    assert sorted(i for cols in grupos.values() for i in cols[1:]) == list(range(1, len(rotulos)))
    assert [rotulos[i] for i in grupos["margem"]] == [
        "Vendedor",
        "Margem",
        "Vencido na carteira",
        "Prazo de recebimento",
    ]
    assert report["grupoPadrao"] == "vendas"
    assert "Mix meta" not in rotulos
    assert "Vencido na carteira" in rotulos
    assert report["filtros"] == [{"coluna": 1, "rotulo": "Canal", "todos": "Todos os canais"}]
    assert rotulos[1] == "Canal"
    # com filtro, sem a nota dos códigos fora da tabela
    assert "nota" not in report
    # 6 meses num ano só: só o mês, com o "*" da projeção no fim
    calor = next(c for c in corpo["cartoes"] if c["id"] == "atingimento-6-meses")
    assert calor["limite"] == 10
    assert [c["rotulo"] for c in calor["colunas"]][1:7] == [
        "mai",
        "jun",
        "jul",
        "ago",
        "set",
        "out*",
    ]


def test_equipe_sem_filtro_lista_os_codigos_fora(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(equipe, "ler_dados", lambda *a: _dados_equipe())
    monkeypatch.setattr(equipe, "ler_carteiras", lambda *a: {})
    corpo = _payload("equipe-comercial", equipe.montar(_ctx(), None, CARGA, {}))

    report = next(c for c in corpo["cartoes"] if c["id"] == "report-equipe")
    assert report["nota"] == (
        "Ficam fora da tabela os códigos de vendedor com venda no mês e sem meta: 99."
    )
    # sem o resumo por vendedor, não há rampa nem "novo"
    ids = [c["id"] for c in corpo["cartoes"]]
    assert "rampa" not in ids
    assert len(corpo["destaques"]) == 2


# ---------- Clientes ----------


def _dados_clientes() -> clientes.DadosClientes:
    d = clientes.DadosClientes()
    d.meses[OUTUBRO] = clientes.MesAtendimentos(D(30000), 10, 45)
    for k, m in enumerate(_meses(12)):
        d.meses[m] = clientes.MesAtendimentos(D(100000 + 1000 * k), 40, 200)
    dia = base.meses_antes(OUTUBRO, 6)[0]
    while dia <= ULTIMA_VENDA:
        if dia.weekday() < 6:
            d.dias[dia] = (D(3000), 2 if dia.weekday() == 0 else 1)
        dia += timedelta(days=1)
    d.faixas = {0: (20, D(5000)), 1: (30, D(30000)), 3: (5, D(60000))}
    d.limites = [D(500), D(1000), D(2000)]
    d.produtos = [
        _produto("p1", 700, 600),
        _produto("p2", 150, 90),
        _produto("p3", 100, 70),
        _produto("p4", 30, 10),
        # sem venda desde maio
        _produto("p5", 20, 5, recente=0, ultima=date(2026, 5, 10)),
    ]
    return d


def _inicio_com_junto(
    monkeypatch: pytest.MonkeyPatch, modulo: Any, mes_do_panorama: date
) -> dict[str, Any]:
    """`ler_inicio` que devolve as linhas de `junto` (um marcador) e guarda o que recebeu."""
    visto: dict[str, Any] = {}
    panorama = base.Panorama(mes=mes_do_panorama, ultimo_dia=ULTIMA_VENDA, linhas=[])

    def ler_inicio(conn: Any, ctx: Any, f: Any, mes: Any, **kw: Any) -> base.InicioPainel:
        visto["junto"] = kw.get("junto")
        junto = {nome: ["marcador"] for nome in kw.get("junto") or {}}
        return base.InicioPainel(panorama, VENDEDORES, _metas(), {}, junto)

    def ler_dados(*a: Any) -> Any:
        visto["releu"] = True
        return _dados_vendas() if modulo is vendas else _dados_clientes()

    monkeypatch.setattr(modulo, "ler_inicio", ler_inicio)
    monkeypatch.setattr(modulo, "ler_dados", ler_dados)
    return visto


@pytest.mark.parametrize("modulo", [vendas, clientes])
def test_sem_filtro_a_consulta_principal_vai_com_o_panorama(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch, modulo: Any
) -> None:
    # o mês da carga é o do panorama: as linhas de `junto` valem, sem reler
    visto = _inicio_com_junto(monkeypatch, modulo, OUTUBRO)
    dados = _dados_vendas() if modulo is vendas else _dados_clientes()
    lidas: list[Any] = []

    def das_linhas(rows: Any, *a: Any) -> Any:
        lidas.append(rows)
        return dados

    monkeypatch.setattr(modulo, "dados_das_linhas", das_linhas)
    conteudo = modulo.montar(_ctx(), None, CARGA, {})
    assert conteudo.cartoes
    assert set(visto["junto"]) == {"dados"}
    assert lidas == [["marcador"]]
    assert "releu" not in visto


@pytest.mark.parametrize("modulo", [vendas, clientes])
def test_com_o_palpite_errado_rele_com_o_mes_do_panorama(
    leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch, modulo: Any
) -> None:
    # carga em 1º/11 sem venda ainda: o panorama diz outubro, e a leitura é refeita
    visto = _inicio_com_junto(monkeypatch, modulo, OUTUBRO)
    carga = UltimaCarga(data_snapshot=date(2026, 11, 1), fim=None)
    modulo.montar(_ctx(), None, carga, {})
    assert visto["releu"] is True


def test_clientes_monta_o_painel(leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clientes, "ler_dados", lambda *a: _dados_clientes())
    corpo = _payload("clientes", clientes.montar(_ctx(), None, CARGA, {}))

    assert corpo["filtros"] == []
    assert "aviso" not in corpo
    assert corpo["kpis"] == []
    assert corpo["apoios"] == []
    topo = corpo["destaques"]
    assert [k["rotulo"] for k in topo] == [
        "Ticket médio",
        "Projeção de pedidos",
        "Itens por pedido",
        "Pedidos por dia útil",
    ]
    assert all(k["padrao"] == "vgx" for k in topo)
    # sem orçado: contra a média dos 12 meses (40 pedidos); 10 em 7 dias úteis → 30
    projecao = topo[1]
    assert projecao["valor"]["valor"] == 30
    assert projecao["curto"] == "média de 12 meses 40"
    assert projecao["delta"] == "\u221225,0%"
    assert projecao["status"] == "critico"
    assert projecao["telaDestino"] == "vendas"
    assert len(projecao["tendencia"]["real"]) == 6
    ids = [(c["id"], c["tipo"], c["largura"]) for c in corpo["cartoes"]]
    assert ids == [
        ("atend-ticket", "cl-atend-ticket", 12),
        ("abc", "cl-abc", 12),
        ("itens-abc", "cl-itens", 12),
        ("dia-semana", "cl-dia-semana", 6),
        ("faixas-ticket", "cl-faixas", 6),
        ("cesta", "cl-cesta", 12),
    ]
    atend = corpo["cartoes"][0]
    meses = atend["atendimentos"]["meses"]
    # 12 meses e outubro: até hoje 10, projeção 30
    assert len(meses) == 13
    assert meses[-1] == {
        "rotulo": "out-26",
        "valor": 30,
        "atual": True,
        "ate": 10,
        "titulo": "out-26 · este mês",
    }
    assert atend["ticket"]["referencia"]["tipo"] == "media"
    assert atend["legenda"]["orcado"] is None

    abc = corpo["cartoes"][1]
    assert "(a curva A) são poucos" in abc["explicacaoSimples"]
    assert "cinza" not in abc["explicacaoSimples"]
    for chave in ("pctItens", "pctReceita", "pctMargem"):
        assert sum(k[chave] for k in abc["classes"]) == 100
    assert abc["pareto"]["classes"] == ["A", "A", "B", "C", "C"]
    assert abc["pareto"]["cortes"] == [{"apos": 2, "rotulo": "85%"}, {"apos": 3, "rotulo": "95%"}]
    assert abc["classes"][2]["mudou"] == "1 sem venda há mais de 90 dias"

    itens = corpo["cartoes"][2]
    curva_a, _, curva_c = itens["curvas"]
    # na A, p1 tem margem de 14,3%: abaixo de 27%
    assert curva_a["linhas"][0]["status"] == "atencao"
    assert curva_a["linhas"][0]["motivo"].startswith("margem baixa")
    # na C, do que menos vende, com o sem venda primeiro
    assert [x["nome"] for x in curva_c["linhas"]] == ["p5", "p4"]
    assert curva_c["linhas"][0]["semVenda"] == "sem venda"
    assert curva_c["linhas"][0]["vs3"] is None
    assert curva_c["verTodos"] is None
    assert len(curva_a["linhas"][0]["serie"]) == 12

    faixas = corpo["cartoes"][4]
    for chave in ("atendimentos", "faturamento"):
        assert sum(f[chave] for f in faixas["faixas"]) == 100
    assert [f["rotulo"] for f in faixas["faixas"]] == [
        "Até R$ 500",
        "R$ 500 a 1 mil",
        "R$ 1 a 2 mil",
        "Acima de R$ 2 mil",
    ]
    assert faixas["periodo"].startswith("Últimos 3 meses · faixas pelo ticket médio")

    dias = corpo["cartoes"][3]["dias"]
    # sem venda no domingo
    assert [d["rotulo"] for d in dias] == ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]


@pytest.mark.parametrize("carga", [CARGA, UltimaCarga(data_snapshot=date(2026, 11, 1), fim=None)])
def test_clientes_fala_em_pedidos(
    carga: UltimaCarga, leituras: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com o mês aberto e com ele fechado, "atendimentos" fica só nas chaves do contrato."""
    monkeypatch.setattr(clientes, "ler_dados", lambda *a: _dados_clientes())
    corpo = _payload("clientes", clientes.montar(_ctx(), None, carga, {}))

    def textos(valor: Any) -> list[str]:
        if isinstance(valor, dict):
            return [t for v in valor.values() for t in textos(v)]
        if isinstance(valor, list):
            return [t for v in valor for t in textos(v)]
        return [valor] if isinstance(valor, str) else []

    aberto = carga is CARGA
    assert corpo["destaques"][1]["rotulo"] == (
        "Projeção de pedidos" if aberto else "Pedidos do mês"
    )
    assert len(corpo["cartoes"]) == 6
    assert [t for t in textos(corpo) if "atendimento" in t.lower()] == []


@pytest.mark.parametrize(
    ("variacao", "status"),
    [("8.3", "saudavel"), ("0", "saudavel"), ("-0.1", "atencao"), ("-10.4", "atencao")],
)
def test_status_do_dia_da_semana(variacao: str, status: str) -> None:
    assert status_dia_semana(D(variacao)) == status


def _dia_semana(*dias: tuple[str, str | None]) -> tuple[Any, str]:
    """O cartão a partir de (pedidos por dia, os dos 3 meses anteriores), de segunda em
    diante, e a leitura em texto."""
    semana = [
        clientes.DiaDaSemana(k, D(recente), None if antes is None else D(antes), D(500))
        for k, (recente, antes) in enumerate(dias)
    ]
    # o cartão só usa o mês e os dias da semana do cálculo
    calculo: Any = SimpleNamespace(mes=OUTUBRO, semana=semana)
    cartao = clientes.cartao_dia_semana(calculo)
    assert cartao is not None
    return cartao, "".join(t.texto for t in cartao.leitura)


def test_dia_da_semana_azul_igual_ou_acima_e_amarelo_abaixo() -> None:
    cartao, _ = _dia_semana(
        ("110", "100"),
        ("100", "100"),
        ("98", "100"),
        # a cor segue o número que aparece: −0,04% é "+0,0%"
        ("99.96", "100"),
        ("90", None),
    )
    assert [(d.variacao, d.status) for d in cartao.dias] == [
        ("+10,0%", "saudavel"),
        ("+0,0%", "saudavel"),
        ("\u22122,0%", "atencao"),
        ("+0,0%", "saudavel"),
        ("–", None),
    ]
    assert cartao.legenda.acima == "Igual ou acima dos 3 meses antes"
    assert cartao.legenda.caiu == "Abaixo dos 3 meses antes"
    assert cartao.regra == REGRA_CL_DIA_SEMANA
    textos = " ".join([cartao.explicacao_simples or "", cartao.regra, cartao.legenda.caiu])
    assert "laranja" not in textos.lower()
    assert "5%" not in textos


@pytest.mark.parametrize(
    ("dias", "leitura"),
    [
        (
            [("110", "100"), ("90", "90"), ("80", None)],
            "Segunda é o dia mais forte, com 110 pedidos por dia em média. Nenhum dia ficou "
            "abaixo da média dos 3 meses anteriores.",
        ),
        # sem os 3 meses anteriores em dia nenhum, não fala em comparação
        (
            [("110", None), ("90", None)],
            "Segunda é o dia mais forte, com 110 pedidos por dia em média.",
        ),
        (
            [("110", "100"), ("89", "90")],
            "Terça teve queda: 1 pedido a menos por dia do que nos 3 meses anteriores. Segunda "
            "segue o dia mais forte.",
        ),
        # loja pequena: a queda de menos de 1 pedido por dia aparece com uma casa
        (
            [("5", "5"), ("4", "4.3")],
            "Terça teve queda: 0,3 pedidos a menos por dia do que nos 3 meses anteriores. "
            "Segunda segue o dia mais forte.",
        ),
        (
            [("110", "100"), ("88", "90"), ("80", "85")],
            "Quarta e terça tiveram queda: 5 e 2 pedidos a menos por dia do que nos 3 meses "
            "anteriores. Segunda segue o dia mais forte.",
        ),
        (
            [("110", "100"), ("88", "90"), ("80", "85"), ("70", "79")],
            "Quinta e quarta tiveram as maiores quedas: 9 e 5 pedidos a menos por dia do que "
            "nos 3 meses anteriores. Outro dia também ficou abaixo. Segunda segue o dia mais "
            "forte.",
        ),
        # os números do demo: cinco dias em queda, só os dois maiores citados
        (
            [("117", "121"), ("108", "111"), ("102", "106"), ("103", "115"), ("107", "116")],
            "Quinta e sexta tiveram as maiores quedas: 12 e 9 pedidos a menos por dia do que "
            "nos 3 meses anteriores. Outros 3 dias também ficaram abaixo. Segunda segue o dia "
            "mais forte.",
        ),
    ],
    ids=["sem-queda", "sem-base", "uma", "menos-de-um", "duas", "tres", "todas"],
)
def test_leitura_do_dia_da_semana(dias: list[tuple[str, str | None]], leitura: str) -> None:
    assert _dia_semana(*dias)[1] == leitura


def test_clientes_nao_tem_filtro(leituras: dict[str, Any]) -> None:
    with pytest.raises(HTTPException) as erro:
        clientes.montar(_ctx(), None, CARGA, {"canal": "varejo"})
    assert erro.value.status_code == 422


def test_carteiras_com_o_vencido_no_fim_de_cada_mes() -> None:
    linhas = [
        {
            "parte": "prazo",
            "vendedor": "1",
            "posicao": None,
            "vencido": None,
            "dias_valor": D(2800),
            "pago": D(100),
        },
        {
            "parte": "prazo",
            "vendedor": "2",
            "posicao": None,
            "vencido": None,
            "dias_valor": None,
            "pago": None,
        },
        {
            "parte": "vencido",
            "vendedor": "1",
            "posicao": date(2026, 9, 30),
            "vencido": D(700),
            "dias_valor": None,
            "pago": None,
        },
        {
            "parte": "vencido",
            "vendedor": "1",
            "posicao": date(2026, 10, 12),
            "vencido": D(1000),
            "dias_valor": None,
            "pago": None,
        },
    ]
    carteiras = equipe.carteiras_das_linhas(linhas, date(2026, 10, 12))

    um = carteiras["1"]
    assert (um.vencido, um.prazo) == (D(1000), D(28))
    assert um.vencido_mensal == {date(2026, 9, 1): D(700), OUTUBRO: D(1000)}
    # sem título vencido na posição de hoje: zero; sem pagamento no período: sem prazo
    assert (carteiras["2"].vencido, carteiras["2"].prazo) == (D(0), None)
