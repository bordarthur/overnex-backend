"""FIN-03 — Receber e pagar: regras — sem banco.

As leituras (fontes e as duas idas ao banco) são trocadas por linhas fictícias; contas,
textos, cartões e o contrato rodam de verdade.
"""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.core.db import Sessao
from app.seguranca.acesso import ContextoConsolidado
from app.seguranca.auth import UsuarioToken
from app.telas.calendario import feriados_nacionais, ultimo_dia_do_mes
from app.telas.moldura import Cliente, UltimaCarga
from app.telas.paineis import fluxo_caixa
from app.telas.paineis import receber_pagar as rp
from app.telas.paineis.base import Conteudo
from app.telas.paineis.contrato import (
    PainelPayload,
)
from app.telas.visao_geral.vendas import TabelaDoCliente, mes_menos

D = Decimal
CARGA = UltimaCarga(data_snapshot=date(2026, 10, 13), fim=None)
OUTUBRO = date(2026, 10, 1)


def _ctx(distribuidora: bool = False) -> ContextoConsolidado:
    sessao = Sessao(conn=object(), usuario=UsuarioToken(id_autenticacao=UUID(int=1)))  # type: ignore[arg-type]
    return ContextoConsolidado(
        sessao=sessao,
        usuario_id=UUID(int=2),
        cliente_id=UUID(int=3),
        unidades=None,
        empresas=(UUID(int=4),),
        papel="gestor",
        codigo_tela="FIN-03",
        ve_dado_nominal=True,
        setor_das_empresas=((UUID(int=4), "distribuidora" if distribuidora else None),),
    )


def _tabela(nome: str, papeis: dict[str, str]) -> TabelaDoCliente:
    return TabelaDoCliente(nome, papeis, frozenset(), frozenset(papeis.values()))


def _fontes(*, vendedor: bool = True, limite: bool = True, pagar: bool = True) -> rp.Fontes:
    receber = dict(rp.COLUNAS_RECEBER_PAINEL)
    if not vendedor:
        receber.pop("vendedor")
    clientes = dict(rp.COLUNAS_CLIENTE)
    if not limite:
        clientes.pop("limite")
    return rp.Fontes(
        receber=[_tabela("f_receitas", receber)],
        pagar=[_tabela("f_despesas", dict(rp.COLUNAS_PAGAR_PAINEL))] if pagar else [],
        clientes=[_tabela("d_cliente", clientes)],
        fornecedores=[_tabela("d_fornecedor", dict(rp.COLUNAS_FORNECEDOR))],
        vendedores=[_tabela("d_vendedor", dict(rp.COLUNAS_VENDEDOR))],
    )


def _carteira(**valores: int) -> list[Decimal]:
    base = dict.fromkeys(rp.CARTEIRA, 0)
    base.update(valores)
    return [D(base[k]) for k in rp.CARTEIRA]


def _lado(carteira: list[Decimal], prazo: int, vencido_pct: int = 5) -> list[dict[str, Any]]:
    """Carteira de hoje, 12 fins de mês com 1.000 em aberto e `vencido_pct`% vencido (o
    último 8%) a 20 dias de atraso médio, pagos de 1.000 por mês com o `prazo`, 12 safras e
    5.300 a vencer em 30 dias no começo de cada mês do minigráfico."""
    linhas: list[dict[str, Any]] = [{"parte": "carteira", "dia": None, "v": carteira}]
    for n in range(12, 0, -1):
        m = mes_menos(OUTUBRO, n)
        pct = 8 if n == 1 else vencido_pct
        faixas = [D(pct) * 10 * f for f in (D("0.4"), D("0.3"), D("0.2"), D("0.1"), D(0))]
        linhas.append(
            {
                "parte": "serie",
                "dia": ultimo_dia_do_mes(m),
                "v": [*faixas, D(1000), sum(faixas, D(0)) * 20],
            }
        )
        linhas.append({"parte": "pagos", "dia": m, "v": [D(1000), D(1000 * prazo)]})
        if n <= 5:
            linhas.append({"parte": "inicios", "dia": m, "v": [D(5300)]})
    for n in range(12, 0, -1):
        m = mes_menos(OUTUBRO, n)
        linhas.append({"parte": "safra", "dia": m, "v": [D(1000), D(100 + n), D(50), D(30), D(20)]})
    return linhas


def _pessoa(codigo: str, nome: str | None, **campos: Any) -> dict[str, Any]:
    p: dict[str, Any] = {
        "pessoa": codigo,
        "nome": nome,
        "aberto": D(0),
        "vencido": D(0),
        "atraso": None,
        "aberto_total": D(0),
        "vencido_total": False,
        "vendedor": None,
        "historico": None,
        "historico_pago": None,
        "ultima": date(2026, 10, 1),
        "limite": None,
        "ordem_cobrar": None,
        "ordem_aberto": None,
        "ordem_limite": None,
        "tem_limite": True,
    }
    p.update(campos)
    return p


CLIENTES = [
    _pessoa(
        "10",
        "MERCANTIL AURORA",
        aberto=D(142000),
        vencido=D(58200),
        atraso=12,
        aberto_total=D(142000),
        vencido_total=True,
        vendedor="1",
        historico=D(1000),
        historico_pago=D(800),
        ultima=date(2026, 7, 1),
        limite=D(60000),
        ordem_cobrar=1,
        ordem_aberto=1,
        ordem_limite=1,
    ),
    _pessoa(
        "11",
        None,
        aberto=D(30000),
        vencido=D(9800),
        atraso=97,
        aberto_total=D(30000),
        vencido_total=True,
        vendedor="2",
        ordem_cobrar=2,
        ordem_aberto=2,
    ),
]
FORNECEDORES = [_pessoa("90", "Frigorífico Boi Bom", aberto=D(1060000), ordem_aberto=1)]


def _feriados(_conn: Any, _cliente: Any, inicio: date, fim: date) -> set[date]:
    todos = set().union(*(feriados_nacionais(a) for a in range(inicio.year, fim.year + 1)))
    return {d for d in todos if inicio <= d <= fim}


@pytest.fixture
def leituras(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    estado: dict[str, Any] = {
        "fontes": _fontes(),
        "receber": _lado(
            _carteira(
                a_vencer=6602,
                compensando=0,
                ate_30=320,
                ate_60=98,
                ate_90=52,
                mais_90=58,
                prox_7=1200,
                prox_15=2600,
                prox_30=5200,
                pessoas_atraso=64,
                pessoas=1400,
                dias_vencido=528 * 30,
            ),
            prazo=30,
        ),
        # a pagar: 3.000 lançados em 30 dias contra 6.000 pagos por mês
        "pagar": _lado(
            _carteira(
                a_vencer=4874,
                ate_30=40,
                prox_7=500,
                prox_15=1000,
                prox_30=3000,
                semana_1=500,
                semana_2=400,
                semana_3=560,
                semana_4=2010,
            ),
            prazo=24,
        ),
        "chamadas": [],
    }
    for linha in estado["pagar"]:
        if linha["parte"] == "pagos":
            linha["v"] = [D(6000), D(6000 * 24)]

    def em_uma_ida(conn: Any, consultas: dict[str, Any]) -> dict[str, Any]:
        estado["chamadas"].append(sorted(consultas))
        linhas = {
            "codigos": [{"vendedor": "1"}, {"vendedor": "2"}],
            "cadastro": [{"codigo": "1", "nome": "DIEGO ALVES"}, {"codigo": "2", "nome": None}],
            "receber": estado["receber"],
            "clientes": CLIENTES,
            "pagar": estado["pagar"],
            "fornecedores": FORNECEDORES,
        }
        return {nome: linhas[nome] for nome in consultas}

    monkeypatch.setattr(rp, "fontes", lambda conn, ctx: estado["fontes"])
    monkeypatch.setattr(rp, "em_uma_ida", em_uma_ida)
    monkeypatch.setattr(rp, "feriados", _feriados)
    # 20 dias de estoque (só com o módulo Distribuidora)
    monkeypatch.setattr(rp, "cobertura_media", lambda ctx, data: D(20))
    # o saldo do fluxo de caixa (sem saldo cadastrado: None)
    estado["saldo"] = None
    monkeypatch.setattr(fluxo_caixa, "saldo_ate", lambda ctx, ate: estado["saldo"])
    estado["monkeypatch"] = monkeypatch
    return estado


def _montar(
    pedidos: dict[str, str | None] | None = None,
    escolhido: date | None = None,
    distribuidora: bool = False,
) -> Conteudo:
    return rp.montar(_ctx(distribuidora), escolhido, CARGA, pedidos or {})


def _cartao(c: Conteudo, id_: str) -> Any:
    return next(x for x in c.cartoes if x.id == id_)


def _payload(c: Conteudo) -> dict[str, Any]:
    return PainelPayload(
        tela="receber-pagar",
        versao_contrato="1.0",
        cliente=Cliente(nome="X", sigla="X", logo_url=None),
        dados_ate=CARGA.data_snapshot,
        atualizado_em=None,
        filtros=c.filtros,
        destaques=c.destaques,
        kpis=c.kpis,
        apoios=c.apoios,
        cartoes=c.cartoes,
    ).model_dump(mode="json", by_alias=True, exclude_defaults=True)


# ---------- regras ----------


def test_posicao_d2_e_fins_de_mes(leituras: dict[str, Any]) -> None:
    pos = rp.posicao(object(), _ctx(), date(2026, 10, 13))  # type: ignore[arg-type]
    # 12/10 é feriado: o D+2 de 08/10 cai em 13/10
    assert pos.limite == date(2026, 10, 8)
    assert pos.fins[0] == date(2025, 10, 31)
    assert pos.fins[-1] == date(2026, 9, 30)
    assert len(pos.limites) == 12
    # o começo dos 5 meses fechados do minigráfico
    assert pos.inicios == [date(2026, m, 1) for m in (5, 6, 7, 8, 9)]


def test_chance_de_receber() -> None:
    def chance(pago: int | None) -> tuple[str, str | None]:
        historico = None if pago is None else D(100)
        p = rp.pessoas_das_linhas(
            [_pessoa("1", "X", historico=historico, historico_pago=D(pago or 0))]
        )[0][0]
        return rp._chance(p)

    assert chance(95) == ("Alta", "saudavel")
    assert chance(90) == ("Alta", "saudavel")
    assert chance(75) == ("Média", "atencao")
    assert chance(10) == ("Baixa", "critico")
    assert chance(None) == ("sem histórico", None)


def test_opcoes_de_vendedor_pelo_nome_do_cadastro() -> None:
    o = rp.opcoes_vendedor(["2", "1", "3"], {"1": "DIEGO ALVES", "2": None})
    assert o is not None
    assert [(x.id, x.rotulo) for x in o.filtro.opcoes] == [
        ("todos", "Todos"),
        ("diego-alves", "Diego Alves"),
        ("vendedor-2", "Vendedor 2"),
        ("vendedor-3", "Vendedor 3"),
    ]
    assert o.valores["diego-alves"] == ("1",)
    assert rp.opcoes_vendedor([], {}) is None


IDS = ["caixa", "contas", "prazos", "safra", "inad12", "idade", "ciclo"]
IDS_MODULO = ["modulo-distribuidora", "cobrar", "limite"]


def test_tela_completa_sem_o_modulo(leituras: dict[str, Any]) -> None:
    corpo = _payload(_montar())

    # sem unidade da Distribuidora: sem o filtro de atraso e sem o módulo
    assert [f["id"] for f in corpo["filtros"]] == ["vendedor"]
    assert corpo["kpis"] == []
    assert [c["id"] for c in corpo["cartoes"]] == IDS
    assert [c["tipo"] for c in corpo["cartoes"]] == [
        "rp-cascata",
        "rp-lados",
        "rp-prazos",
        "rp-safra",
        "rp-inad12",
        "rp-idade",
        "rp-ciclo",
    ]
    assert [d["rotulo"] for d in corpo["destaques"]] == [
        "A receber em 30 dias",
        "A pagar em 30 dias",
        "Inadimplência",
    ]
    assert all(d["padrao"] == "vgx" for d in corpo["destaques"])
    # as leituras numa ida só
    assert leituras["chamadas"] == [
        ["cadastro", "clientes", "codigos", "fornecedores", "pagar", "receber"]
    ]


def test_com_o_modulo_distribuidora(leituras: dict[str, Any]) -> None:
    corpo = _payload(_montar(distribuidora=True))

    assert [f["id"] for f in corpo["filtros"]] == ["vendedor", "atraso"]
    assert [c["id"] for c in corpo["cartoes"]] == IDS + IDS_MODULO
    modulo = corpo["cartoes"][len(IDS)]
    assert modulo["tipo"] == "rp-modulo"
    assert modulo["rotulo"] == "Módulo Distribuidora"
    # o estoque entra no ciclo
    ciclo = next(c for c in corpo["cartoes"] if c["id"] == "ciclo")
    assert ciclo["hoje"]["apoio"] == "estoque + receber − pagar"
    venda = ciclo["hoje"]["linhas"][0]
    assert [e["tom"] for e in venda["etapas"]] == ["estoque", "recebimento"]
    # 20 de estoque + 30 de recebimento − 24 de pagamento
    preso = ciclo["hoje"]["linhas"][2]["etapas"][0]
    assert (preso["de"], preso["ate"], preso["rotulo"]) == (24, 50, "Preso 26 d")
    assert ciclo["mensal"]["serie"]["valores"][-1] == 26


def test_prazo_zero_no_mes_aberto_nao_vira_o_do_mes_anterior(leituras: dict[str, Any]) -> None:
    """Auditoria de 16/12/2026, OV-02: recebimento à vista no mês aberto é prazo 0, não
    falta de dado. Sem estoque, o ciclo é 0 − 24 = −24 (antes ia aos 30 do mês anterior)."""
    leituras["receber"].append({"parte": "pagos", "dia": OUTUBRO, "v": [D(1000), D(0)]})
    corpo = _payload(_montar())

    ciclo = next(c for c in corpo["cartoes"] if c["id"] == "ciclo")
    assert ciclo["mensal"]["serie"]["valores"][-1] == -24
    prazos = next(c for c in corpo["cartoes"] if c["id"] == "prazos")
    recebimento = prazos["grupos"][0]["itens"][1]
    assert recebimento["rotulo"] == "Prazo médio de recebimento"
    assert recebimento["valor"]["valor"] == 0


def test_sem_liquidacao_no_mes_aberto_usa_o_ultimo_mes_fechado(leituras: dict[str, Any]) -> None:
    # sem pagos no mês aberto: 30 de recebimento (último fechado) − 24 de pagamento
    ciclo = next(c for c in _payload(_montar())["cartoes"] if c["id"] == "ciclo")
    assert ciclo["mensal"]["serie"]["valores"][-1] == 6


def test_destaques(leituras: dict[str, Any]) -> None:
    receber, pagar, inad = _payload(_montar())["destaques"]

    assert receber["valor"] == {"valor": 5200.0, "unidade": "brl", "compacto": False}
    assert receber["curto"] == "carteira R$ 7 mil"
    assert "status" not in receber
    assert receber["tendencia"]["real"] == [5300.0, 5300.0, 5300.0, 5300.0, 5300.0, 5200.0]
    # 3.000 lançados contra a mediana de 6.000: 50%, atenção
    assert pagar["curto"] == "50% da mediana paga"
    assert pagar["status"] == "atencao"
    assert "Faltam lançar R$ 3 mil" in pagar["explicacao"]
    # 528 ÷ 7.130 = 7,4% contra a média 5,25% (11 meses de 5% e um de 8%): +2,1 p.p., crítico
    assert inad["valor"]["valor"] == pytest.approx(7.41, abs=0.01)
    assert inad["delta"] == "+2,1 p.p."
    assert inad["deltaRuim"] is True
    assert inad["status"] == "critico"
    assert inad["curto"] == "média de 12 meses 5,3%"
    assert len(inad["tendencia"]["real"]) == 6


def test_cascata_pela_mediana_paga(leituras: dict[str, Any]) -> None:
    caixa = _payload(_montar())["cartoes"][0]

    assert caixa["janelaPadrao"] == 2
    assert caixa["telaDestino"] == "fluxo-caixa"
    assert caixa["legenda"]["falta"] == "Contas a lançar, pela mediana paga"
    j30 = caixa["janelas"][2]
    assert j30["receber"]["valor"] == 5200
    assert j30["pagar"]["valor"] == 3000
    # 6.000 pagos por mês: faltam 3.000 em 30 dias
    assert j30["falta"]["valor"] == 3000
    # sem saldo: o fim é a sobra da janela
    assert j30["fim"]["lancado"]["texto"] == "entra mais do que sai"


def test_lados(leituras: dict[str, Any]) -> None:
    contas = _payload(_montar())["cartoes"][1]
    receber, pagar = contas["lados"]

    assert [f["id"] for f in receber["faixas"]] == [
        "mais_90",
        "ate_90",
        "ate_60",
        "ate_30",
        "compensando",
        "a_vencer",
    ]
    # o em compensação zerado fica (o quadro apaga); o a vencer não tem quadro
    assert receber["faixas"][4]["valor"] == 0
    assert receber["faixas"][5]["quadro"] is False
    assert receber["faixas"][0]["quadro"] is True
    assert receber["faixas"][0]["vencido"] is True
    assert receber["vencido"]["valor"]["valor"] == 528
    assert receber["vencido"]["texto"] == "7,4% da carteira · 64 clientes"
    maiores = receber["maiores"]
    assert maiores["colunas"] == ["Cliente", "Vencido", "A vencer", "Total", "%"]
    assert maiores["linhas"][0]["nome"] == "Mercantil Aurora"
    assert maiores["linhas"][0]["vencido"] == 58200
    assert maiores["linhas"][0]["aVencer"] == 83800
    # no a pagar, sem faixa de compensação, e o aviso do lançado
    assert "compensando" not in [f["id"] for f in pagar["faixas"]]
    assert pagar["alerta"]["texto"] == "só 50% lançado"
    assert pagar["maiores"]["linhas"][0]["vencido"] is None


def test_prazos(leituras: dict[str, Any]) -> None:
    prazos = _payload(_montar())["cartoes"][2]

    assert [g["rotulo"] for g in prazos["grupos"]] == ["A receber", "A pagar"]
    rotulos = [i["rotulo"] for g in prazos["grupos"] for i in g["itens"]]
    assert rotulos == [
        "Prazo médio vencido",
        "Prazo médio de recebimento",
        "Prazo médio vencido a pagar",
        "Prazo médio de pagamento",
    ]
    pagamento = prazos["grupos"][1]["itens"][1]
    # no pagamento, menos dias é pior: 24 contra a média 24
    assert pagamento["valor"]["valor"] == 24
    assert pagamento["delta"] == "na média"
    vencido = prazos["grupos"][0]["itens"][0]
    # hoje: 15.840 ÷ 528 = 30 dias; média: 20
    assert vencido["valor"]["valor"] == 30
    assert vencido["delta"] == "+10 dias"
    assert vencido["status"] == "critico"
    assert vencido["deltaRuim"] is True
    recebimento = prazos["grupos"][0]["itens"][1]
    assert recebimento["valor"]["valor"] == 30
    assert recebimento["delta"] == "na média"


def test_safra_com_a_media_de_12_meses(leituras: dict[str, Any]) -> None:
    safra = _payload(_montar())["cartoes"][3]

    assert len(safra["linhas"]) == 6
    assert safra["linhas"][0]["mes"] == "abr-26"
    # setembro ainda não fez 15 dias (30/09 + 15 = 15/10 > 13/10): tudo null; agosto fez 15
    # e 30 dias, não 60
    assert {c["valor"] for c in safra["linhas"][-1]["celulas"]} == {None}
    agosto = safra["linhas"][-2]["celulas"]
    assert agosto[0]["valor"] is not None
    assert agosto[1]["valor"] is not None
    assert agosto[2] == {"valor": None, "status": None}
    assert safra["vazio"] == "—"
    assert [x["status"] for x in safra["legenda"]] == ["saudavel", "atencao", "critico"]


def test_status_da_safra_nas_fronteiras() -> None:
    from app.telas.regras_m38 import status_safra

    assert status_safra(D(10), D(10)) == "saudavel"
    assert status_safra(D("11.5"), D(10)) == "atencao"
    assert status_safra(D("11.6"), D(10)) == "critico"


def test_inad12_e_idade(leituras: dict[str, Any]) -> None:
    cartoes = {c["id"]: c for c in _payload(_montar())["cartoes"]}
    inad = cartoes["inad12"]
    assert len(inad["serie"]["rotulos"]) == 13
    assert inad["serie"]["titulos"][-1] == "out-26 · até 13/10"
    assert inad["serie"]["media"]["rotulo"] == "5,3%"
    assert inad["serie"]["marcos"][0]["i"] == 0
    assert inad["legenda"]["atual"] == "Outubro, até 13/10"

    idade = cartoes["idade"]
    assert [s["tom"] for s in idade["series"]] == ["warn", "c1", "c2", "c3"]
    assert len(idade["totais"]) == 12
    # o primeiro mês: 50 vencidos, 35 de 1 a 30 dias (70%)
    assert idade["totais"][0] == 50
    assert idade["series"][0]["participacoes"][0] == 70


def test_quem_cobrar(leituras: dict[str, Any]) -> None:
    cobrar = next(
        c for c in _payload(_montar(distribuidora=True))["cartoes"] if c["id"] == "cobrar"
    )

    assert cobrar["colunas"] == ["Cliente", "Vencido", "Atraso", "Chance", "Vendedor"]
    aurora, sem_nome = cobrar["linhas"]
    assert aurora["motivo"] == "parou de comprar"
    assert (aurora["chance"], aurora["chanceStatus"]) == ("Média", "atencao")
    assert aurora["vendedor"] == "Diego"
    assert sem_nome["nome"] == "Cliente 11"
    assert sem_nome["chanceStatus"] is None
    assert sem_nome["motivo"] is None
    assert cobrar["botoes"]["todos"] == "Ver todos os 2"
    assert cobrar["primeiras"] == 2


def test_limite_de_credito(leituras: dict[str, Any]) -> None:
    limite = next(
        c for c in _payload(_montar(distribuidora=True))["cartoes"] if c["id"] == "limite"
    )
    assert limite["linhas"] == [
        {
            "nome": "Mercantil Aurora",
            "motivo": "tem título vencido",
            "limite": 60000,
            "aberto": 142000,
            "excesso": 82000,
        }
    ]
    # todas as linhas; o front mostra as 10 primeiras, com os botões do Quem cobrar
    assert limite["primeiras"] == 1
    assert limite["botoes"] == {"todos": "Ver todos os 1", "menos": "Ver só os maiores"}
    # sem limite no cadastro, o Quem cobrar fica sozinho na fileira
    leituras["fontes"] = _fontes(limite=False)
    corpo = _payload(_montar(distribuidora=True))
    assert [c["id"] for c in corpo["cartoes"]][-2:] == ["modulo-distribuidora", "cobrar"]
    assert corpo["cartoes"][-1]["largura"] == 12


def test_filtro_de_vendedor_tira_a_cascata(leituras: dict[str, Any]) -> None:
    corpo = _payload(_montar({"vendedor": "diego-alves"}))
    assert "caixa" not in [c["id"] for c in corpo["cartoes"]]
    assert corpo["cartoes"][0]["lados"][0]["titulo"] == "Contas a receber do vendedor"


def test_sem_vendedor_nos_titulos(leituras: dict[str, Any]) -> None:
    leituras["fontes"] = _fontes(vendedor=False)
    corpo = _payload(_montar(distribuidora=True))
    assert [f["id"] for f in corpo["filtros"]] == ["atraso"]
    cobrar = next(c for c in corpo["cartoes"] if c["id"] == "cobrar")
    assert "Vendedor" not in cobrar["colunas"]
    assert {ln["vendedor"] for ln in cobrar["linhas"]} == {"—"}


def test_so_a_receber(leituras: dict[str, Any]) -> None:
    leituras["fontes"] = _fontes(pagar=False)
    corpo = _payload(_montar())
    ids = [c["id"] for c in corpo["cartoes"]]
    # sem o a pagar: sem cascata e sem ciclo
    assert "caixa" not in ids
    assert "ciclo" not in ids
    assert [d["rotulo"] for d in corpo["destaques"]] == ["A receber em 30 dias", "Inadimplência"]


def test_filtro_desconhecido_422(leituras: dict[str, Any]) -> None:
    for pedidos in ({"vendedor": "fulano"}, {"atraso": "ontem"}):
        with pytest.raises(HTTPException) as erro:
            _montar(pedidos, distribuidora=True)
        assert erro.value.status_code == 422
    # sem o módulo, o filtro de atraso não existe
    with pytest.raises(HTTPException):
        _montar({"atraso": "ate-30"})


def test_sem_titulos_vem_vazio(leituras: dict[str, Any]) -> None:
    leituras["fontes"] = rp.Fontes([], [], [], [], [])
    assert _montar().cartoes == []
    with pytest.raises(HTTPException):
        _montar({"vendedor": "x"})


def test_mes_fechado_usa_o_fim_do_mes(leituras: dict[str, Any]) -> None:
    visto: dict[str, Any] = {}
    real = rp.posicao

    def posicao(conn: Any, ctx: Any, hoje: date) -> Any:
        visto["hoje"] = hoje
        return real(conn, ctx, hoje)

    leituras["monkeypatch"].setattr(rp, "posicao", posicao)
    rp.montar(_ctx(), date(2026, 8, 1), CARGA, {})
    assert visto["hoje"] == date(2026, 8, 31)


def test_cascata_com_o_saldo_do_fluxo_de_caixa(leituras: dict[str, Any]) -> None:
    leituras["saldo"] = fluxo_caixa.SaldoCaixa(dia=date(2026, 10, 12), valor=D(1000), minimo=D(500))
    caixa = _payload(_montar())["cartoes"][0]

    assert caixa["saldo"]["valor"] == 1000
    assert caixa["minimo"] == {"valor": 500, "rotulo": "caixa mínimo R$ 500"}
    assert caixa["legenda"]["saldo"] == "Saldo hoje"
    # 30 dias: 1.000 + 5.200 − 3.000
    j30 = caixa["janelas"][2]
    assert j30["fim"]["lancado"]["valor"]["valor"] == 3200
    assert j30["fim"]["lancado"]["texto"] == "caixa no fim"
    # com filtro de vendedor, sem cascata e sem ler o saldo
    leituras["saldo"] = None
    assert "caixa" not in [
        c["id"] for c in _payload(_montar({"vendedor": "diego-alves"}))["cartoes"]
    ]
