"""Painel Estoque (EST-01): a regra (a do Power BI da PJ) e a rota — sem banco."""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Sessao, get_sessao
from app.main import create_app
from app.seguranca.auth import UsuarioToken
from app.telas import preleitura
from app.telas.moldura import Cliente, UltimaCarga
from app.telas.paineis import estoque
from app.telas.paineis import router as paineis
from app.telas.paineis.contrato import CartaoAcoesBcg, CartaoBcg, PainelPayload
from app.telas.paineis.estoque import (
    ABACAXI,
    ESTRELA,
    INTERROGACAO,
    VACA,
    Cortes,
    Familia,
    Produto,
    classes,
    cortes,
    dias_de_venda,
    dias_ideais,
    frescor,
    montar_bcg,
    principais,
    quadrante,
    um_ano_antes,
)
from app.telas.preleitura import Inicio
from tests import estoque_demo

D = Decimal
# dias de segunda a sábado num ano (a venda por dia dos produtos de teste)
DIAS_ANO = D(312)


def _p(
    codigo: str,
    faturado: int,
    margem: int,
    quantidade: int = 100,
    *,
    cobertura: float | None = 20,
    familia: str = "Cortes",
    secao: str | None = "BOVINOS",
    dias: int = 10,
) -> Produto:
    """Produto com a margem pedida, a venda espalhada no ano e o estoque para `cobertura`
    dias de venda (None = sem estoque hoje)."""
    fat = D(faturado)
    custo = fat * (100 - margem) / 100
    venda_dia = custo / DIAS_ANO
    return Produto(
        codigo=codigo,
        nome=f"Produto {codigo}",
        familia=familia,
        secao=secao,
        faturado=fat,
        custo_vendas=custo,
        estoque=D(0) if cobertura is None else venda_dia * D(str(cobertura)),
        dias_ideais=D(dias),
        venda_dia=venda_dia,
        quantidade=D(quantidade),
    )


# ---------- a regra ----------


def test_ideal_e_a_venda_por_dia_vezes_os_dias_ideais() -> None:
    p = Produto("1", "P", "F", None, D(1200), D(840), D(150), D(10), venda_dia=D(10))
    # o estoque mínimo do BI: 10 por dia × 10 dias
    assert p.ideal == 100
    assert p.cobertura == 15
    assert not p.abaixo_do_ideal
    assert p.margem == 30
    abaixo = Produto("2", "P", "F", None, D(1200), D(840), D(90), D(10), venda_dia=D(10))
    assert abaixo.abaixo_do_ideal


def test_dias_de_venda_sao_os_de_segunda_a_sabado_dos_60_dias() -> None:
    # 14/08 a 12/10/2026: 9 domingos
    assert dias_de_venda(date(2026, 10, 12)) == 51
    # 12/08 a 10/10/2026: 8 domingos
    assert dias_de_venda(date(2026, 10, 10)) == 52


def test_sem_venda_nos_60_dias_cobre_sempre_e_nao_fica_abaixo() -> None:
    p = Produto("1", "P", "F", None, D(1000), D(700), D(50), D(10))
    assert (p.ideal, p.cobertura, p.abaixo_do_ideal) == (0, None, False)


def test_principais_e_a_curva_a_com_o_produto_que_passa_dos_80() -> None:
    # 50 + 30 = 80 de 100: o segundo fecha os 80%, e ninguém mais entra
    lista = [_p("a", 50, 30), _p("b", 30, 30), _p("c", 15, 30), _p("d", 5, 30)]
    assert [p.codigo for p in principais(lista)] == ["a", "b"]
    # 50 + 20 = 70 < 80: o terceiro passa dos 80% e entra
    lista = [_p("a", 50, 30), _p("b", 20, 30), _p("c", 20, 30), _p("d", 10, 30)]
    assert [p.codigo for p in principais(lista)] == ["a", "b", "c"]


def test_principais_no_maximo_40_e_sem_quem_nao_vendeu() -> None:
    lista = [_p(f"{i:03}", 100, 30) for i in range(60)] + [_p("zero", 0, 30)]
    escolhidos = principais(lista)
    assert len(escolhidos) == 40
    assert "zero" not in {p.codigo for p in escolhidos}


# famílias: Nobres (Estrela), Aves (Vaca leiteira), Suínos (Interrogação), Miúdos (Abacaxi).
# Quantidade: 1800 + 3600 + 120 + 240 = 5760, 120 por mês por família; margem: 212 + 94 +
# 50 + 5 = 361 mil, R$ 62,67 por unidade
CARTEIRA = [
    _p("1", 270_000, 40, 1200, cobertura=5, familia="Nobres"),  # abaixo do ideal
    _p("2", 260_000, 40, 600, familia="Nobres", secao="AVES"),
    _p("3", 250_000, 20, 2400, familia="Aves", secao="AVES"),
    _p("4", 220_000, 20, 1200, familia="Aves", secao="AVES"),
    _p("5", 100_000, 50, 120, familia="Suínos", secao="SUÍNOS"),
    _p("6", 50_000, 10, 240, familia="Miúdos"),
]


def test_familia_volume_por_mes_e_margem_unitaria() -> None:
    f = Familia("Nobres", tuple(CARTEIRA[:2]))
    # [SomaQuantidadePorMes]: 1800 ÷ 12
    assert f.por_mes == 150
    # [Margem Unit.]: (530 mil − 318 mil) ÷ 1800
    assert f.margem_unitaria is not None
    assert round(f.margem_unitaria, 2) == D("117.78")
    assert Familia("Vazia", (_p("x", 100, 30, 0),)).margem_unitaria is None


def test_cortes_nas_medias_de_todas_as_familias() -> None:
    c = cortes(CARTEIRA)
    assert c is not None
    # [giro_medio_mes]: 5760 ÷ 12 ÷ 4 famílias
    assert c.por_mes == 120
    # [Margem Unit. Geral]: 361 mil ÷ 5760
    assert round(c.margem_unitaria, 2) == D("62.67")
    assert cortes([_p("1", 100, 30, 0)]) is None


@pytest.mark.parametrize(
    ("por_mes", "margem", "esperado"),
    [
        (D(150), D(80), ESTRELA),
        (D(120), D(60), ESTRELA),  # empate vai para cima e para a direita (o BI: "Outro")
        (D(150), D(20), VACA),
        (D(50), D(80), INTERROGACAO),
        (D(50), D(20), ABACAXI),
    ],
)
def test_quadrante(por_mes: Decimal, margem: Decimal, esperado: str) -> None:
    assert quadrante(por_mes, margem, Cortes(por_mes=D(120), margem_unitaria=D(60))) == esperado


def test_classe_do_produto_e_a_da_familia() -> None:
    k = classes(CARTEIRA)
    assert k == {"1": ESTRELA, "2": ESTRELA, "3": VACA, "4": VACA, "5": INTERROGACAO, "6": ABACAXI}
    # família sem venda em 12 meses: Abacaxi
    assert classes([*CARTEIRA, _p("7", 0, 0, 0, familia="Nova")])["7"] == ABACAXI


def _bcg(
    lista: list[Produto], secoes: tuple[str, ...] | None = None, classe: Any = None
) -> tuple[CartaoBcg, CartaoAcoesBcg]:
    cartoes = montar_bcg(lista, secoes, classe)
    assert cartoes is not None
    return cartoes


def test_cartao_bcg_familias_sem_abrir_e_os_cortes() -> None:
    bcg, _ = _bcg(CARTEIRA)
    assert (bcg.tipo, bcg.largura, bcg.id) == ("bcg", 8, "matriz-bcg")
    assert bcg.corte_x.rotulo == "média 120 por mês"
    assert bcg.corte_y.rotulo == "média R$ 62,67"
    assert (bcg.eixo_x.unidade, bcg.eixo_y.unidade) == ("qtd", "brl")
    assert [k.id for k in bcg.quadrantes] == [ESTRELA, VACA, INTERROGACAO, ABACAXI]
    assert bcg.trilha == "4 famílias vendidas em 12 meses"
    assert [(p.nome, p.quadrante) for p in bcg.pontos] == [
        ("Nobres", ESTRELA),
        ("Aves", VACA),
        ("Suínos", INTERROGACAO),
        ("Miúdos", ABACAXI),
    ]
    nobres = bcg.pontos[0]
    assert (nobres.x, nobres.y) == (150, D("117.78"))
    # o BI não classifica produto: a família não abre
    assert all(p.produtos is None and p.trilha is None for p in bcg.pontos)
    assert [i.rotulo for i in nobres.dica] == [
        "Seção",
        "Produtos",
        "Quadrante",
        "Volume vendido",
        "Margem unitária",
        "Margem bruta",
        "Faturamento 12m",
        "Estoque hoje",
    ]
    assert (nobres.dica[0].valor, nobres.dica[3].valor) == ("Várias", "150 por mês")
    assert nobres.dica[4].valor == "R$ 117,78"
    assert bcg.nota is None


def test_secao_soma_so_os_produtos_dela_sem_mudar_cortes_nem_quadrante() -> None:
    todos, _ = _bcg(CARTEIRA)
    bovinos, _ = _bcg(CARTEIRA, secoes=("BOVINOS",))
    assert (bovinos.corte_x, bovinos.corte_y) == (todos.corte_x, todos.corte_y)
    assert [p.nome for p in bovinos.pontos] == ["Nobres", "Miúdos"]
    nobres = bovinos.pontos[0]
    # só o produto 1: 1200 ÷ 12 = 100 por mês, abaixo do corte, e continua Estrela
    assert (nobres.x, nobres.quadrante) == (100, ESTRELA)
    assert bovinos.trilha == "2 famílias vendidas em 12 meses"
    assert not any(p.apagado for p in bovinos.pontos)


def test_classe_mostra_so_as_familias_dela() -> None:
    estrelas, acoes = _bcg(CARTEIRA, classe=ESTRELA)
    assert [p.nome for p in estrelas.pontos] == ["Nobres"]
    assert all(p.rotular for p in estrelas.pontos)
    assert estrelas.trilha == "1 família Estrela"
    assert estrelas.subtitulo == "Só as famílias Estrela, 12 meses. Toque no quadrante para voltar."
    vacas, _ = _bcg(CARTEIRA, secoes=("BOVINOS",), classe=VACA)
    assert (vacas.pontos, vacas.trilha) == ([], "0 famílias Vaca leiteira")
    # o "O que fazer" só marca a classe
    assert [i.selecionado for i in acoes.itens] == [True, False, False, False]


def test_classe_rotula_so_as_8_maiores() -> None:
    lista = [_p(f"{i:02}", 1000 - i, 60, 500, familia=f"F{i}") for i in range(12)]
    lista += [_p(f"x{i}", 10, 10, 10, familia=f"X{i}") for i in range(12)]
    estrelas, _ = _bcg(lista, classe=ESTRELA)
    assert len(estrelas.pontos) == 12
    assert [p.rotular for p in estrelas.pontos].count(True) == 8
    assert all(p.rotular for p in estrelas.pontos[:8])


def test_acoes_contam_as_familias_respeitam_a_secao_e_ignoram_a_classe() -> None:
    _, acoes = _bcg(CARTEIRA, classe=VACA)
    assert (acoes.tipo, acoes.largura) == ("acoes-bcg", 4)
    por_quad = {i.quadrante: i for i in acoes.itens}
    assert list(por_quad) == [ESTRELA, VACA, INTERROGACAO, ABACAXI]
    assert [i.selecionado for i in acoes.itens] == [False, True, False, False]
    assert por_quad[ESTRELA].acao == "Repor e não deixar faltar."
    assert por_quad[ESTRELA].numeros[0].rotulo == "Famílias"
    assert por_quad[ESTRELA].numeros[0].valor.valor == 1  # type: ignore[union-attr]
    # o produto 1 (Estrela) cobre 5 dias, abaixo dos 10 ideais
    assert por_quad[ESTRELA].nota == "1 produto abaixo do ideal"
    assert por_quad[ESTRELA].numeros[2].status == "critico"
    # o alerta vira o sinal do cartão; padrão M3.8: cabeçalho e explicação
    assert (acoes.status, acoes.cabecalho, bool(acoes.explicacao)) == ("critico", "vgx", True)
    # vaca: 470 de 1.150 mil faturados; interrogação, 100
    assert por_quad[VACA].nota == "41% do faturamento"
    assert por_quad[INTERROGACAO].nota == "9% do faturamento"
    assert por_quad[ABACAXI].nota == "7% do estoque"
    assert por_quad[ABACAXI].numeros[2].status is None

    _, so_aves = _bcg(CARTEIRA, secoes=("AVES",))
    por_quad = {i.quadrante: i for i in so_aves.itens}
    # o produto 2, da família Nobres, está na seção Aves e no ideal
    assert por_quad[ESTRELA].nota == "nenhum produto abaixo do ideal"
    assert por_quad[ESTRELA].numeros[2].status is None
    # na seção Aves, a vaca faz 470 de 730 mil
    assert por_quad[VACA].nota == "64% do faturamento"


def test_alerta_do_abacaxi_acima_de_20_por_cento_do_estoque() -> None:
    _, acoes = _bcg(CARTEIRA, secoes=("BOVINOS",))
    abacaxi = next(i for i in acoes.itens if i.quadrante == ABACAXI)
    # Bovinos: o estoque do 6 (20 dias de 45 mil ÷ 312) contra o do 1 (5 dias de 162 mil ÷ 312)
    assert abacaxi.nota == "53% do estoque"
    assert abacaxi.numeros[2].status == "critico"


def test_sem_venda_nenhum_cartao() -> None:
    assert montar_bcg([_p("1", 0, 30, 0)], None, None) is None


def test_dias_ideais_do_parametro() -> None:
    # o padrão é o do estoque mínimo do BI da PJ
    assert dias_ideais(None) == (D(10), {})
    assert dias_ideais({"padrao": 12, "secoes": {"Aves ": 8}}) == (D(12), {"aves": D(8)})
    # inválido: o padrão
    assert dias_ideais({"padrao": "muitos"}) == (D(10), {})


def test_frescor_e_janela() -> None:
    fim = datetime(2026, 10, 12, 12, 0, tzinfo=UTC)
    carga = UltimaCarga(date(2026, 10, 12), fim)
    assert frescor(carga, date(2026, 10, 12)) == "Estoque de hoje, 12/10, atualizado às 9h"
    tarde = UltimaCarga(date(2026, 10, 11), datetime(2026, 10, 11, 12, 14, tzinfo=UTC))
    assert frescor(tarde, date(2026, 10, 12)) == "Estoque de 11/10, atualizado às 9h14"
    assert um_ano_antes(date(2028, 2, 29)) == date(2027, 2, 28)
    assert um_ano_antes(date(2026, 10, 12)) == date(2025, 10, 12)


def test_demo_bate_com_a_regra() -> None:
    # demo/estoque.json sai de tests/estoque_demo.py pela regra de verdade
    original = json.loads((paineis.DEMO / "estoque.json").read_text("utf-8"))
    assert estoque_demo.como_json(estoque_demo.payload()) == original
    bcg = original["cartoes"][0]
    assert bcg["trilha"] == "16 famílias vendidas em 12 meses"
    assert (bcg["corteX"]["rotulo"], bcg["corteY"]["rotulo"]) == (
        "média 26.189 por mês",
        "média R$ 7,00",
    )


# ---------- a rota ----------

USUARIO = UUID("d1000000-0000-4000-8000-00000000000a")
CLIENTE = UUID("c1000000-0000-4000-8000-00000000000a")
EMPRESA = UUID("e1000000-0000-4000-8000-0000000000a1")
# unidade de outro setor do mesmo cliente
LOJA = UUID("e1000000-0000-4000-8000-0000000000a2")


class _Resultado:
    def __init__(self, linha: dict[str, Any]) -> None:
        self.linha = linha

    def fetchone(self) -> dict[str, Any]:
        return self.linha


class _Conexao:
    def __init__(self, unidades: dict[UUID, str | None]) -> None:
        # unidade liberada → setor dela
        self.unidades = unidades

    def execute(self, consulta: str, params: Any = None) -> _Resultado:
        assert "seg.contexto_acesso" in consulta
        return _Resultado(
            {
                "usuario_id": USUARIO,
                "ativo": True,
                "vinculos": [{"cliente_id": str(CLIENTE), "papel": "gestor"}],
                "perfis_tela": {str(CLIENTE): False},
                "empresas": [
                    {"cliente_id": str(CLIENTE), "empresa_id": str(u), "setor": s}
                    for u, s in self.unidades.items()
                ],
                "perfil": "cliente_principal",
                "cliente_id": CLIENTE,
                "setores": sorted({s for s in self.unidades.values() if s}),
            }
        )


@pytest.fixture
def estado(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    e: dict[str, Any] = {
        "unidades": {EMPRESA: "distribuidora"},
        "carga": UltimaCarga(date(2026, 10, 12), datetime(2026, 10, 12, 12, tzinfo=UTC)),
        "lidos": (CARTEIRA, ["BOVINOS", "AVES"]),
    }

    def preler(sessao: Any, cliente_id: Any, *, com_meses: bool = False) -> Inicio:
        return Inicio(
            carga=e["carga"],
            cliente=Cliente(nome="Alfa", sigla="AL", logo_url=None),
            meses=None,
            versao="",
        )

    monkeypatch.setattr(paineis, "preler", preler)
    for modulo in (paineis, preleitura):
        monkeypatch.setattr(modulo, "consultas_adiantadas", lambda conn, **_: {})

    def ler_produtos(ctx: Any, data: Any) -> Any:
        e["somadas"] = (ctx.unidades, ctx.empresas)
        return e["lidos"]

    monkeypatch.setattr(estoque, "ler_produtos", ler_produtos)
    return e


@pytest.fixture
def client(estado: dict[str, Any]) -> Iterator[TestClient]:
    app = create_app()
    settings = get_settings().model_copy(update={"visao_geral_cache_segundos": 0})
    app.dependency_overrides[get_sessao] = lambda: Sessao(
        conn=_Conexao(estado["unidades"]),  # type: ignore[arg-type]
        usuario=UsuarioToken(id_autenticacao=UUID(int=1)),
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_rota_monta_a_bcg_com_os_filtros_e_o_frescor(client: TestClient) -> None:
    r = client.get("/api/telas/estoque", params={"secao": "aves", "classe": "vaca-leiteira"})

    assert r.status_code == 200
    corpo = PainelPayload.model_validate(r.json())
    assert corpo.tela == "estoque"
    assert corpo.frescor is not None
    assert corpo.frescor.startswith("Estoque de")
    assert [f.id for f in corpo.filtros] == ["secao", "classe", "lista"]
    assert [o.id for o in corpo.filtros[0].opcoes] == ["todas", "aves", "bovinos"]
    # a chave do dinheiro preso vai no cabeçalho do cartão
    assert corpo.filtros[2].cartao == "excesso-parados"
    assert [c.tipo for c in corpo.cartoes] == [
        "bcg",
        "acoes-bcg",
        "real-ideal",
        "saude-estoque",
        "tabela",
        "tabela",
    ]
    assert [c.id for c in corpo.cartoes][2:] == [
        "real-ideal",
        "saude-estoque",
        "criticos",
        "excesso-parados",
    ]
    # com a seção, o real contra ideal vem aberto nela
    assert r.json()["cartoes"][2]["aberto"] == ["aves"]
    # padrão M3.8: o topo em destaques (ItemVgx), kpis vazio
    assert corpo.kpis == []
    assert [
        (k.rotulo, r.json()["destaques"][i]["padrao"]) for i, k in enumerate(corpo.destaques)
    ] == [
        ("Valor em estoque", "vgx"),
        ("Acima do ideal", "vgx"),
        ("Abaixo do ideal", "vgx"),
        ("Cobertura média", "vgx"),
    ]
    assert all(c.cabecalho == "vgx" for c in corpo.cartoes)
    assert corpo.aviso is not None
    # o "i" vem pronto
    assert all(c.explicacao for c in corpo.cartoes)
    # o JSON traz apagado e rotular também quando falsos
    ponto = r.json()["cartoes"][0]["pontos"][0]
    assert {"apagado", "rotular", "produtos", "trilha", "subtituloAberto"} <= ponto.keys()
    # painel de um setor: sempre com o escopo
    assert r.json()["escopo"] == {
        "setores": ["distribuidora"],
        "rotulo": "Este painel soma só a Distribuidora",
    }


def test_soma_so_as_unidades_do_setor(client: TestClient, estado: dict[str, Any]) -> None:
    estado["unidades"] = {EMPRESA: "distribuidora", LOJA: "varejo"}
    r = client.get("/api/telas/estoque", params={"unidades": f"{EMPRESA},{LOJA}"})
    assert r.status_code == 200
    assert estado["somadas"] == ((EMPRESA,), (EMPRESA,))
    assert r.json()["escopo"]["setores"] == ["distribuidora"]


def test_sem_unidade_pedida_do_setor_so_o_aviso(client: TestClient, estado: dict[str, Any]) -> None:
    estado["unidades"] = {EMPRESA: "distribuidora", LOJA: "varejo"}
    r = client.get("/api/telas/estoque", params={"unidades": str(LOJA)})
    assert r.status_code == 200
    corpo = r.json()
    assert "somadas" not in estado  # nem chega a ler o estoque
    assert (corpo["cartoes"], corpo["kpis"], corpo["filtros"]) == ([], [], [])
    assert corpo["escopo"] == {
        "setores": ["distribuidora"],
        "rotulo": "Este painel soma só a Distribuidora",
    }
    assert corpo["aviso"] == {
        "tom": "info",
        "texto": [
            {
                "texto": "Estoque é um painel da Distribuidora. Volta quando ela estiver "
                "marcada em Negócios."
            }
        ],
    }


@pytest.mark.parametrize(
    "params", [{"classe": "outra"}, {"secao": "nao-existe"}, {"lista": "todos"}]
)
def test_filtro_invalido_422(client: TestClient, params: dict[str, str]) -> None:
    r = client.get("/api/telas/estoque", params=params)
    assert (r.status_code, r.json()) == (422, {"detail": "Filtro inválido."})


def test_sem_fonte_de_estoque_so_os_filtros(client: TestClient, estado: dict[str, Any]) -> None:
    estado["lidos"] = None
    corpo = client.get("/api/telas/estoque").json()
    assert corpo["cartoes"] == []
    assert [f["id"] for f in corpo["filtros"]] == ["classe"]


@pytest.mark.parametrize("setor", ["industria", None])
def test_sem_unidade_liberada_do_setor_403(
    client: TestClient, estado: dict[str, Any], setor: str | None
) -> None:
    estado["unidades"] = {EMPRESA: setor}
    r = client.get("/api/telas/estoque")
    assert (r.status_code, r.json()) == (403, {"detail": "Acesso negado."})
