"""GET /api/telas/logistica (LOG-01) contra o banco local: as consultas das entregas (com o
custo das vendas do pedido e o cliente), dos cadastros de rotas, veículos e motoristas, da
folha e da DRE (a leitura do Resultado).

Alfa (Ana; as duas unidades são Distribuidora no seed; carga de 12/10/2026): a carga C1 saiu
em 08/10 com dois pedidos (um em D+1, outro em D+2), num VUC de 1 t a 90%; a C0, de 01/09,
fica fora dos 30 dias, mas entra na margem de setembro, o último mês fechado da DRE.
Setembro: receita de R$ 100 mil, R$ 4 mil em 130.03.01 e R$ 1 mil da folha da Logística (a
Comercial fica fora).
"""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import CLIENTE_A, OID_A, auth

pytestmark = pytest.mark.db

LOGISTICA = "/api/telas/logistica"
PERFIL_ANA = "f1000000-0000-4000-8000-00000000000a"
TABELAS = (
    "f_entregas",
    "d_rotas",
    "d_veiculos",
    "d_motorista",
    "d_cliente",
    "f_vendas",
    "f_lancamentos_agrupados",
    "f_folha",
)
CAMINHOS = [f"dataflow/dbo_{t}_teste_log/dbo_{t}_teste_log.parquet" for t in TABELAS]
COLUNAS_VENDAS = (
    '{"data": "en_dataemissao", "valor": "en_valortotal", "custo": "en_custototal",'
    ' "pedido": "en_numpedido"}'
)

DADOS = (
    """
    insert into mart.d_rotas (_linha, _cliente_id, "en_nomerota", "en_cidades")
    values (1, %(c)s, 'Rota A', 'Fortaleza')
    """,
    """
    insert into mart.d_veiculos (_linha, _cliente_id, "en_codigoveiculo", "en_tipo",
    "en_placa")
    values (1, %(c)s, '1', 'VUC', 'AAA1A11')
    """,
    """
    insert into mart.d_motorista (_linha, _cliente_id, "en_codigomotorista", "en_nome")
    values (1, %(c)s, 'M1', 'ANA SILVA')
    """,
    """
    insert into mart.d_cliente (_linha, _cliente_id, "en_codigocliente", "en_fantasia",
    "en_cidade", "en_bairro")
    values (1, %(c)s, 'K1', 'Mercadinho Sol', 'Fortaleza', 'Centro'),
    (2, %(c)s, 'K2', 'Padaria Lua', 'Fortaleza', 'Aldeota')
    """,
    """
    insert into mart.f_vendas (_linha, _cliente_id, "en_dataemissao", "en_numpedido",
    "en_valortotal", "en_custototal")
    values (1, %(c)s, '2026-10-07', '1', 1000, 700),
    (2, %(c)s, '2026-10-06', '2', 800, 600),
    (3, %(c)s, '2026-08-31', '0', 50000, 30000)
    """,
    """
    insert into mart.f_lancamentos_agrupados (_linha, _cliente_id, "Data", "Id_Descritivo",
    "Valor")
    values (1, %(c)s, '2026-09-01', '100.01.01', 100000),
    (2, %(c)s, '2026-09-01', '130.03.01', -4000),
    (3, %(c)s, '2026-08-01', '100.01.01', 100000),
    (4, %(c)s, '2026-08-01', '130.03.01', -2000)
    """,
    """
    insert into mart.f_folha (_linha, _cliente_id, "Data", "NOME", "SETOR", "Valor")
    values (1, %(c)s, '2026-09-01', 'JOAO', 'Logística', 1000),
    (2, %(c)s, '2026-09-01', 'MARIA', 'Comercial', 5000)
    """,
)


@pytest.fixture
def entregas_da_ana(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    for tabela, caminho in zip(TABELAS, CAMINHOS, strict=True):
        admin_conn.execute(
            """
            insert into cfg.fonte_carga
                (cliente_id, tipo, caminho_bucket, ativo, tabela_destino, contem_dado_nominal,
                 colunas_modelo)
            values (%s, 'tabela', %s, false, %s, true, %s)
            """,
            (CLIENTE_A, caminho, tabela, COLUNAS_VENDAS if tabela == "f_vendas" else "{}"),
        )
    admin_conn.execute(
        """
        insert into mart.f_entregas
            (_linha, _cliente_id, "en_numcarga", "en_numpedido", "en_datapedido",
             "en_datasaida", "en_datachegada", "en_capacidade", "en_codigoveiculo",
             "en_codigomotorista", "en_nomerota", "en_codigocliente", "en_pesocarga",
             "en_valorpedido", "en_pesopedido")
        values (1, %(c)s, 'C1', '1', '2026-10-07', '2026-10-08', '2026-10-08', 1000, '1',
                'M1', 'Rota A', 'K1', 900, 1000, 500),
               (2, %(c)s, 'C1', '2', '2026-10-06', '2026-10-08', '2026-10-08', 1000, '1',
                'M1', 'Rota A', 'K2', 900, 800, 400),
               (3, %(c)s, 'C0', '0', '2026-08-31', '2026-09-01', '2026-09-01', 1000, '1',
                'M1', 'Rota A', 'K1', 950, 50000, 950)
        """,
        {"c": CLIENTE_A},
    )
    for comando in DADOS:
        admin_conn.execute(comando, {"c": CLIENTE_A})
    admin_conn.execute(
        "insert into cfg.cliente_tela (cliente_id, codigo_tela, ligada)"
        " values (%s, 'LOG-01', true)",
        (CLIENTE_A,),
    )
    admin_conn.execute(
        "insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal)"
        " values (%s, 'LOG-01', true)",
        (PERFIL_ANA,),
    )
    yield
    admin_conn.execute("delete from cfg.perfil_tela where codigo_tela = 'LOG-01'")
    admin_conn.execute("delete from cfg.cliente_tela where codigo_tela = 'LOG-01'")
    for tabela in TABELAS:
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_A,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_A, CAMINHOS),
    )


@pytest.mark.usefixtures("entregas_da_ana")
def test_logistica_monta_com_os_dados_do_banco(client: TestClient) -> None:
    r = client.get(LOGISTICA, headers=auth(OID_A))

    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["aviso"]["texto"][0]["texto"] == (
        "Entregas, prazo e ocupação: últimos 30 dias, de 13/09 a 12/10. Custos: setembro, "
        "último mês fechado na contabilidade."
    )
    topo = {i["rotulo"]: i for i in corpo["destaques"]}
    assert topo["Entregas em 30 dias"]["valor"]["valor"] == 2
    assert topo["Entregues no prazo"]["valor"]["valor"] == 50
    assert topo["Ocupação da frota"]["valor"]["valor"] == 90
    # (4 mil + 1 mil da folha da Logística) ÷ 100 mil
    assert topo["Custo logístico"]["valor"]["valor"] == 5
    cartoes = {c["id"]: c for c in corpo["cartoes"]}
    rota = cartoes["rotas"]["linhas"][0]
    assert rota["celulas"][0] == {"valor": "Rota A", "sub": "Fortaleza", "ordem": "Rota A"}
    # margem da carga: (1.800 − 1.300) ÷ 1.800
    assert rota["celulas"][6]["valor"]["valor"] == pytest.approx(27.78)
    viagem = rota["abre"]["linhas"][0]
    assert viagem["celulas"][1] == {"valor": "VUC 01", "sub": "Ana Silva"}
    pedidos = [p["celulas"][1] for p in viagem["abre"]["linhas"]]
    assert pedidos == [
        {"valor": "Mercadinho Sol", "sub": "Fortaleza · Centro"},
        {"valor": "Padaria Lua", "sub": "Fortaleza · Aldeota"},
    ]
    passos = cartoes["margem-apos-entrega"]["graficos"][0]["grafico"]["passos"]
    assert [(p["rotulo"], p["valor"]) for p in passos] == [
        ("Margem da carga", 20000),
        ("Veículos", -4000),
        ("Pessoal", -1000),
        ("Após entrega", 15000),
    ]
    filtros = {f["id"]: [o["id"] for o in f["opcoes"]] for f in corpo["filtros"]}
    assert filtros == {
        "rota": ["todas", "rota-a"],
        "veiculo": ["todos", "vuc-01-aaa1a11"],
        "motorista": ["todos", "ana-silva"],
        "cidade": ["todas", "fortaleza"],
    }
    r = client.get(LOGISTICA, params={"rota": "rota-b"}, headers=auth(OID_A))
    assert (r.status_code, r.json()) == (422, {"detail": "Filtro inválido."})


@pytest.mark.usefixtures("entregas_da_ana")
def test_sem_entrega_recente_a_janela_termina_na_ultima(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    """As mesmas entregas 30 semanas antes: a janela termina em 12/03/2026, e o histórico
    volta 12 meses a partir dela (abril de 2025, fora dos 12 meses da carga)."""
    admin_conn.execute(
        """
        update mart.f_entregas
           set "en_datapedido" = "en_datapedido" - 210, "en_datasaida" = "en_datasaida" - 210,
               "en_datachegada" = "en_datachegada" - 210
         where _cliente_id = %s
        """,
        (CLIENTE_A,),
    )
    admin_conn.execute(
        """
        insert into mart.f_entregas
            (_linha, _cliente_id, "en_numcarga", "en_numpedido", "en_datapedido",
             "en_datasaida", "en_datachegada", "en_valorpedido", "en_pesopedido")
        values (4, %(c)s, 'V1', '91', '2025-04-01', '2025-04-02', '2025-04-02', 10, 10),
               (5, %(c)s, 'V0', '90', '2025-03-30', '2025-03-31', '2025-03-31', 10, 10),
               -- fica fora: chega depois da carga
               (6, %(c)s, 'F1', '92', '2026-10-30', '2026-11-01', '2026-11-01', 10, 10),
               -- não vale como última entrega: sem a data do pedido
               (7, %(c)s, 'S1', '93', null, '2026-05-01', '2026-05-01', 10, 10)
        """,
        {"c": CLIENTE_A},
    )
    r = client.get(LOGISTICA, headers=auth(OID_A))

    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["aviso"]["texto"][0]["texto"] == (
        "Sem entregas nos 30 dias até 12/10/2026. Entregas, prazo e ocupação mostram as "
        "últimas entregas disponíveis, de 11/02/2026 a 12/03/2026. Custos: setembro de 2026, "
        "último mês fechado na contabilidade."
    )
    topo = {i["rotulo"]: i for i in corpo["destaques"]}
    assert topo["Entregas em 30 dias"]["valor"]["valor"] == 2
    assert topo["Entregues no prazo"]["valor"]["valor"] == 50
    assert topo["Custo logístico"]["valor"]["valor"] == 5
    cartoes = {c["id"]: c for c in corpo["cartoes"]}
    pontos = cartoes["prazo-12-meses"]["graficos"][0]["grafico"]["pontos"]
    assert [(p["rotulo"], p["entregas"]) for p in pontos] == [
        ("abr-25", 1),
        ("fev-26", 1),
        ("mar-26", 2),
    ]
    # o nome do cliente vem nas entregas da janela ancorada
    viagem = cartoes["rotas"]["linhas"][0]["abre"]["linhas"][0]
    assert viagem["abre"]["linhas"][0]["celulas"][1]["valor"] == "Mercadinho Sol"
    assert "margem-apos-entrega" not in cartoes

    r = client.get(LOGISTICA, params={"rota": "rota-a"}, headers=auth(OID_A))
    assert r.json()["destaques"][0]["valor"]["valor"] == 2
