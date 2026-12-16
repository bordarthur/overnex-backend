"""GET /api/telas/estoque (EST-01) contra o banco local: as consultas de vendas, estoque e
cadastro, a janela de 12 meses, o estoque a custo pelo cadastro e o setor.

Alfa (Ana; as duas unidades são Distribuidora no seed; carga de 12/10/2026): o estoque é o do seed
(mart.f_estoque_nilo_maia: P001 com 120 + 15 nas duas empresas, P002 com 40), mais vendas e
cadastro no formato da PJ. Beta (Bruno) não tem unidade com setor: a tela fica negada mesmo
ligada.
"""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import CLIENTE_A, CLIENTE_B, EMPRESA_A1, OID_A, OID_B, auth

pytestmark = pytest.mark.db

ESTOQUE = "/api/telas/estoque"
PERFIL_ANA = "f1000000-0000-4000-8000-00000000000a"
PERFIL_BRUNO = "f1000000-0000-4000-8000-00000000000b"
CAMINHOS = [
    f"dataflow/dbo_{t}_teste_estoque/dbo_{t}_teste_estoque.parquet" for t in ("f_vendas", "d_bitem")
]
COLUNAS_VENDAS = (
    '{"data": "en_dataemissao", "valor": "en_valortotal", "custo": "en_custototal",'
    ' "produto": "en_codigoproduto", "quantidade": "en_quantidade"}'
)


@pytest.fixture
def estoque_da_ana(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    admin_conn.execute(
        """
        insert into cfg.fonte_carga
            (cliente_id, tipo, caminho_bucket, ativo, tabela_destino, contem_dado_nominal,
             colunas_modelo)
        values (%(c)s, 'tabela', %(v)s, false, 'f_vendas', false, %(cols)s),
               (%(c)s, 'tabela', %(b)s, false, 'd_bitem', false, '{}')
        """,
        {"c": CLIENTE_A, "v": CAMINHOS[0], "b": CAMINHOS[1], "cols": COLUNAS_VENDAS},
    )
    # 12 meses até 12/10/2026: a venda de 01/09/2025 fica de fora; 60 dias (a venda por dia):
    # de 14/08 a 12/10/2026, a de 10/05/2026 fica de fora
    admin_conn.execute(
        """
        insert into mart.f_vendas
            (_linha, _cliente_id, "en_dataemissao", "en_codigoproduto", "en_valortotal",
             "en_custototal", "en_quantidade")
        values (1, %(c)s, '2026-10-01', 'P001', 3600, 2160, 60),
               (2, %(c)s, '2026-05-10', 'P001', 2400, 1440, 40),
               (3, %(c)s, '2025-09-01', 'P001', 99999, 1, 9999),
               (4, %(c)s, '2026-10-10', 'P003', 4000, 2000, 100),
               (5, %(c)s, '2026-09-01', 'P002', 3000, 2400, 300)
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.d_bitem
            (_linha, _cliente_id, "en_codigoproduto", "en_nome", "en_grupo", "en_secao",
             "en_custounitario")
        values (1, %(c)s, 'P001', 'PICANHA', 'CORTES NOBRES', 'BOVINOS', 30),
               (2, %(c)s, 'P002', 'FRANGO', 'AVES INTEIRAS', 'AVES', 10),
               (3, %(c)s, 'P003', 'ALCATRA', 'CORTES NOBRES', 'BOVINOS', 25)
        """,
        {"c": CLIENTE_A},
    )
    # o Estoque ligado nos dois clientes e liberado aos perfis da Ana e do Bruno
    admin_conn.execute(
        "insert into cfg.cliente_tela (cliente_id, codigo_tela, ligada)"
        " values (%s, 'EST-01', true), (%s, 'EST-01', true)",
        (CLIENTE_A, CLIENTE_B),
    )
    admin_conn.execute(
        "insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal)"
        " values (%s, 'EST-01', false), (%s, 'EST-01', false)",
        (PERFIL_ANA, PERFIL_BRUNO),
    )
    yield
    admin_conn.execute("delete from cfg.perfil_tela where codigo_tela = 'EST-01'")
    admin_conn.execute("delete from cfg.cliente_tela where codigo_tela = 'EST-01'")
    for tabela in ("f_vendas", "d_bitem"):
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_A,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_A, CAMINHOS),
    )


def _dica(ponto: dict[str, Any]) -> dict[str, Any]:
    return {i["rotulo"]: i["valor"] for i in ponto["dica"]}


@pytest.mark.usefixtures("estoque_da_ana")
def test_estoque_monta_a_bcg_com_os_dados_do_banco(client: TestClient) -> None:
    assert "EST-01" in client.get("/api/sessao", headers=auth(OID_A)).json()["telas"]

    r = client.get(ESTOQUE, headers=auth(OID_A))

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["frescor"].startswith("Estoque de 12/10")
    assert [f["id"] for f in corpo["filtros"]] == ["secao", "classe", "lista"]
    assert [o["id"] for o in corpo["filtros"][0]["opcoes"]] == ["todas", "aves", "bovinos"]
    bcg, acoes, real_ideal, saude, criticos, preso = corpo["cartoes"]
    # o resto do painel: os 4 destaques do topo (padrão M3.8, sem `kpis`), o aviso e os quatro
    # cartões, pela mesma leitura
    assert corpo["kpis"] == []
    assert [k["rotulo"] for k in corpo["destaques"]] == [
        "Valor em estoque",
        "Acima do ideal",
        "Abaixo do ideal",
        "Cobertura média",
    ]
    assert corpo["aviso"]["texto"][0]["texto"].startswith("Retrato do estoque de")
    assert (real_ideal["tipo"], saude["tipo"]) == ("real-ideal", "saude-estoque")
    assert (criticos["id"], preso["id"]) == ("criticos", "excesso-parados")
    # o estoque de hoje soma as duas unidades: P001 (135 × 30) e P002 (40 × 10)
    assert corpo["destaques"][0]["valor"]["valor"] == 4050 + 400
    # a matriz do BI da PJ, por família: Cortes nobres vende 200 em 12 meses (16,7 por mês) e
    # deixa 4.400 (R$ 22 por unidade); Aves inteiras, 300 (25 por mês) e 600 (R$ 2). Cortes:
    # 500 ÷ 12 ÷ 2 famílias ≈ 21 por mês e 5.000 ÷ 500 = R$ 10 por unidade
    assert (bcg["corteX"]["rotulo"], bcg["corteY"]["rotulo"]) == (
        "média 21 por mês",
        "média R$ 10,00",
    )
    assert bcg["trilha"] == "2 famílias vendidas em 12 meses"
    nobres, aves = bcg["pontos"]
    assert (nobres["nome"], aves["nome"]) == ("Cortes nobres", "Aves inteiras")
    assert (nobres["quadrante"], aves["quadrante"]) == ("interrogacao", "vaca-leiteira")
    assert nobres["produtos"] is None
    # a venda de 2025 ficou de fora; o estoque é a quantidade das duas empresas × custo
    assert _dica(nobres)["Faturamento 12m"]["valor"] == 10000
    assert _dica(nobres)["Estoque hoje"]["valor"] == 4050
    assert _dica(nobres)["Volume vendido"] == "17 por mês"
    # venda por dia: o custo dos 60 dias ÷ 51 dias de segunda a sábado. O P002 (400 de
    # estoque) fica abaixo do ideal de 10 dias (2.400 ÷ 51 × 10 ≈ 471) e o P003, zerado
    assert corpo["destaques"][2]["valor"]["valor"] == 2
    estrela, vaca = acoes["itens"][:2]
    assert (estrela["rotulo"], estrela["nota"]) == ("Estrela", "nenhum produto abaixo do ideal")
    assert (vaca["numeros"][0]["rotulo"], vaca["numeros"][0]["valor"]["valor"]) == ("Famílias", 1)

    # o filtro de seção tira as famílias de fora (mockup M3.2.0), sem mudar os cortes
    so_aves = client.get(ESTOQUE, params={"secao": "aves"}, headers=auth(OID_A)).json()
    assert so_aves["cartoes"][0]["corteX"] == bcg["corteX"]
    pontos = so_aves["cartoes"][0]["pontos"]
    assert [(p["nome"], p["apagado"]) for p in pontos] == [("Aves inteiras", False)]


@pytest.mark.usefixtures("estoque_da_ana")
def test_estoque_negado_para_empresa_sem_o_setor(client: TestClient) -> None:
    # a Beta não tem setor: fora do menu e 403, mesmo ligado e liberado ao perfil
    assert "EST-01" not in client.get("/api/sessao", headers=auth(OID_B)).json()["telas"]
    r = client.get(ESTOQUE, headers=auth(OID_B))
    assert (r.status_code, r.json()) == (403, {"detail": "Acesso negado."})


@pytest.fixture
def alfa_industria_de_outro_setor(
    admin_conn: psycopg.Connection[tuple[Any, ...]],
) -> Iterator[None]:
    admin_conn.execute("update cfg.empresa set setor = 'industria' where id = %s", (EMPRESA_A1,))
    yield
    admin_conn.execute(
        "update cfg.empresa set setor = 'distribuidora' where id = %s", (EMPRESA_A1,)
    )


@pytest.mark.usefixtures("estoque_da_ana", "alfa_industria_de_outro_setor")
def test_estoque_soma_so_as_unidades_da_distribuidora(client: TestClient) -> None:
    escopo = {"setores": ["distribuidora"], "rotulo": "Este painel soma só a Distribuidora"}
    # a Alfa Comércio ainda é Distribuidora: o painel vale, só com ela
    assert "EST-01" in client.get("/api/sessao", headers=auth(OID_A)).json()["telas"]
    r = client.get(ESTOQUE, headers=auth(OID_A))
    assert r.status_code == 200
    assert r.json()["escopo"] == escopo

    # só a unidade da Indústria marcada: o aviso, sem cartões
    so_industria = client.get(ESTOQUE, params={"unidades": EMPRESA_A1}, headers=auth(OID_A))
    assert so_industria.status_code == 200
    corpo = so_industria.json()
    assert (corpo["cartoes"], corpo["escopo"]) == ([], escopo)
    assert corpo["aviso"]["texto"][0]["texto"].startswith("Estoque é um painel da Distribuidora.")
