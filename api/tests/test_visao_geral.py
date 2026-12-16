"""GET /api/telas/visao-geral e GET /api/sessao contra o banco local."""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from tests.conftest import (
    CLIENTE_A,
    EMPRESA_A1,
    EMPRESA_A2,
    EMPRESA_B1,
    OID_A,
    OID_B,
    OID_DESCONHECIDO,
    USUARIO_A,
    auth,
)

pytestmark = pytest.mark.db

VISAO_GERAL = "/api/telas/visao-geral"
PREFERENCIA = "/api/telas/visao-geral/preferencias/linhas-custo"
SESSAO = "/api/sessao"
PERIODOS = [{"id": "mes", "rotulo": "Mês"}, {"id": "ano", "rotulo": "Acumulado"}]


@pytest.fixture
def com_demo(client: TestClient) -> Iterator[None]:
    app: Any = client.app
    demo = get_settings().model_copy(update={"visao_geral_demo": True})

    def _settings() -> Settings:
        return demo

    app.dependency_overrides[get_settings] = _settings
    yield
    app.dependency_overrides.pop(get_settings, None)


@pytest.mark.parametrize(
    ("oid", "nome", "sigla", "dados_ate"),
    [
        (OID_A, "Padrão LANN Alfa", "PA", "2026-10-12"),
        (OID_B, "Padrão LANN Beta", "PB", "2026-10-11"),
    ],
)
def test_visao_geral_moldura_do_proprio_cliente(
    client: TestClient, oid: str, nome: str, sigla: str, dados_ate: str
) -> None:
    r = client.get(VISAO_GERAL, headers=auth(oid))

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["tela"] == "visao-geral"
    assert corpo["versaoContrato"] == "1.0"
    assert corpo["cliente"] == {"nome": nome, "sigla": sigla, "logoUrl": None}
    assert corpo["dadosAte"] == dados_ate
    assert corpo["atualizadoEm"].startswith("2026-10-12T")
    assert corpo["periodos"] == PERIODOS
    # padrão M3.8: sem a nota do topo (a chave Mês/Acumulado fica na caixa de cada indicador)
    assert "nota" not in corpo
    # sem regra de indicador ainda
    assert corpo["secoes"] == []


@pytest.mark.usefixtures("com_demo")
def test_visao_geral_demo_traz_as_secoes_do_mockup(client: TestClient) -> None:
    corpo = client.get(VISAO_GERAL, headers=auth(OID_A)).json()

    assert [s["id"] for s in corpo["secoes"]][:1] == ["vendas"]
    # a Meta do mês não tem status: o opcional sem valor sai do JSON (o front usa
    # `campo?:`), não vai como null
    kpi = corpo["secoes"][0]["kpis"][1]
    assert kpi["rotulo"] == "Meta do mês"
    assert "status" not in kpi
    assert "casas" not in kpi["valor"]
    # o cliente continua o do usuário, não o da fixture
    assert corpo["cliente"]["nome"] == "Padrão LANN Alfa"


@pytest.mark.parametrize("empresa", [EMPRESA_A1, EMPRESA_A2])
def test_visao_geral_uma_empresa(client: TestClient, empresa: str) -> None:
    r = client.get(VISAO_GERAL, params={"unidades": empresa}, headers=auth(OID_A))
    assert r.status_code == 200


def test_visao_geral_empresa_de_outro_cliente_403(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    r = client.get(VISAO_GERAL, params={"unidades": EMPRESA_B1}, headers=auth(OID_A))

    assert r.status_code == 403
    assert r.json() == {"detail": "Acesso negado."}
    linha = admin_conn.execute(
        """
        select resultado, etapa_negada
          from seg.log_acesso
         where usuario_id = %s and codigo_tela = 'VG-01'
         order by id desc
         limit 1
        """,
        (USUARIO_A,),
    ).fetchone()
    assert linha == ("negado", 5)


def test_visao_geral_consolidada_registra_sem_empresa(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    assert client.get(VISAO_GERAL, headers=auth(OID_A)).status_code == 200
    linha = admin_conn.execute(
        """
        select resultado, empresa_id
          from seg.log_acesso
         where usuario_id = %s and codigo_tela = 'VG-01'
         order by id desc
         limit 1
        """,
        (USUARIO_A,),
    ).fetchone()
    assert linha == ("permitido", None)


@pytest.fixture
def ana_sem_empresas(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    linhas = admin_conn.execute(
        "delete from seg.usuario_empresa where usuario_id = %s "
        "returning usuario_id, cliente_id, empresa_id",
        (USUARIO_A,),
    ).fetchall()
    yield
    with admin_conn.cursor() as cur:
        cur.executemany(
            "insert into seg.usuario_empresa (usuario_id, cliente_id, empresa_id) "
            "values (%s, %s, %s)",
            linhas,
        )


@pytest.mark.usefixtures("ana_sem_empresas")
def test_visao_geral_consolidada_sem_empresa_no_vinculo_403(client: TestClient) -> None:
    assert client.get(VISAO_GERAL, headers=auth(OID_A)).status_code == 403


@pytest.fixture
def vg_bloqueada_para_ana(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    admin_conn.execute(
        "delete from cfg.perfil_tela "
        "where perfil_id = 'f1000000-0000-4000-8000-00000000000a' and codigo_tela = 'VG-01'"
    )
    yield
    admin_conn.execute(
        "insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal) "
        "values ('f1000000-0000-4000-8000-00000000000a', 'VG-01', false)"
    )


@pytest.mark.usefixtures("vg_bloqueada_para_ana")
def test_visao_geral_tela_nao_liberada_403_e_some_da_sessao(client: TestClient) -> None:
    assert client.get(VISAO_GERAL, headers=auth(OID_A)).status_code == 403
    assert client.get(SESSAO, headers=auth(OID_A)).json()["telas"] == [
        "COM-01",
        "COM-02",
        "COM-03",
        "FIN-01",
        "FIN-02",
        "FIN-03",
    ]


def test_visao_geral_sem_token_401(client: TestClient) -> None:
    assert client.get(VISAO_GERAL).status_code == 401


def test_sessao_da_ana(client: TestClient) -> None:
    r = client.get(SESSAO, headers=auth(OID_A))

    assert r.status_code == 200
    alfa = {
        "nome": "Padrão LANN Alfa",
        "sigla": "PA",
        "logoUrl": None,
        "slug": "padrao-lann-alfa",
    }
    assert r.json() == {
        "usuario": {"nome": "Ana Alfa", "email": "ana@alfa.example"},
        "perfil": {"id": "cliente_principal", "rotulo": "Cliente principal"},
        "gestao": False,
        # um vínculo só: o cliente dela já vem escolhido
        "clientes": [alfa],
        "cliente": alfa,
        "papel": "gestor",
        "empresas": [
            {"id": EMPRESA_A2, "nome": "Alfa Comércio"},
            {"id": EMPRESA_A1, "nome": "Alfa Indústria"},
        ],
        # as duas unidades da Alfa são da Distribuidora, em grupos diferentes (seed)
        "negocios": {
            "setores": [
                {
                    "id": "distribuidora",
                    "rotulo": "Distribuidora",
                    "grupos": [
                        {
                            "id": "distribuidora/Atacado",
                            "rotulo": "Atacado",
                            "unidades": [EMPRESA_A2],
                        },
                        {
                            "id": "distribuidora/Fábrica",
                            "rotulo": "Fábrica",
                            "unidades": [EMPRESA_A1],
                        },
                    ],
                }
            ],
            "telasPorSetor": {},
        },
        "telas": ["COM-01", "COM-02", "COM-03", "FIN-01", "FIN-02", "FIN-03", "VG-01"],
        "periodos": [
            {
                "id": "2026-10",
                "rotulo": "Outubro de 2026",
                "dadosAte": "2026-10-12",
                "ano": 2026,
                "rotuloCurto": "Out",
            }
        ],
        "aviso": None,
    }


def test_sessao_do_bruno_so_ve_o_cliente_dele(client: TestClient) -> None:
    corpo = client.get(SESSAO, headers=auth(OID_B)).json()
    assert corpo["cliente"]["slug"] == "padrao-lann-beta"
    assert [c["slug"] for c in corpo["clientes"]] == ["padrao-lann-beta"]
    assert corpo["empresas"] == [{"id": EMPRESA_B1, "nome": "Beta Serviços"}]


def test_sessao_usuario_desconhecido_403(client: TestClient) -> None:
    r = client.get(SESSAO, headers=auth(OID_DESCONHECIDO))
    assert r.status_code == 403
    assert r.json() == {"detail": "Acesso negado."}


def test_sessao_sem_token_401(client: TestClient) -> None:
    assert client.get(SESSAO).status_code == 401


CLIENTE_B = "c1000000-0000-4000-8000-00000000000b"
CAMINHO_VENDAS = "dataflow/dbo_f_vendas_teste_api/dbo_f_vendas_teste_api.parquet"
CAMINHO_METAS = "dataflow/dbo_f_metas_teste_api/dbo_f_metas_teste_api.parquet"


@pytest.fixture
def vendas_do_bruno(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    # Tabelas sem coluna de empresa, como as da Nilo Maia. Agosto fica de fora: a seção usa
    # o mês mais recente com venda.
    admin_conn.execute(
        """
        insert into cfg.fonte_carga
            (cliente_id, tipo, caminho_bucket, ativo, tabela_destino, contem_dado_nominal)
        values (%(c)s, 'tabela', %(vendas)s, false, 'f_vendas_nilo_maia', true),
               (%(c)s, 'tabela', %(metas)s, false, 'f_metas_nilo_maia', false)
        """,
        {"c": CLIENTE_B, "vendas": CAMINHO_VENDAS, "metas": CAMINHO_METAS},
    )
    admin_conn.execute(
        """
        insert into mart.f_vendas_nilo_maia
            (_linha, _cliente_id, "en_datemicao", "en_codcli", "en_numdoc", "en_VALTOT")
        values (1, %(c)s, '28/08/2026 00:00:00', 'C9', 'P0', 999),
               (2, %(c)s, '01/09/2026 00:00:00', 'C1', 'P1', 600),
               (3, %(c)s, '01/09/2026 00:00:00', 'C1', 'P1', 400),
               (4, %(c)s, '2026-09-15', 'C2', 'P2', 1000),
               (5, %(c)s, 'sem data', 'C3', 'P3', 5000)
        """,
        {"c": CLIENTE_B},
    )
    admin_conn.execute(
        """
        insert into mart.f_metas_nilo_maia (_linha, _cliente_id, "Competencia", "Valor")
        values (1, %(c)s, '01/08/2026 00:00:00', 1000),
               (2, %(c)s, '01/09/2026 00:00:00', 4000)
        """,
        {"c": CLIENTE_B},
    )
    # histórico da carga: agosto (setembro vem da tabela de vendas)
    admin_conn.execute(
        """
        insert into mart.resumo_mensal
            (cliente_id, empresa_id, tabela, medida, mes, valor, data_snapshot)
        values (%(c)s, null, 'f_vendas_nilo_maia', 'faturado', '2026-08-01', 999, '2026-10-11'),
               (%(c)s, null, 'f_vendas_nilo_maia', 'faturado', '2026-09-01', 2000, '2026-10-11')
        """,
        {"c": CLIENTE_B},
    )
    yield
    admin_conn.execute("delete from mart.resumo_mensal where cliente_id = %s", (CLIENTE_B,))
    admin_conn.execute("delete from cfg.parametro_cliente where cliente_id = %s", (CLIENTE_B,))
    admin_conn.execute("delete from cfg.feriado where cliente_id = %s", (CLIENTE_B,))
    for tabela in ("f_vendas_nilo_maia", "f_metas_nilo_maia"):
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_B,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_B, [CAMINHO_VENDAS, CAMINHO_METAS]),
    )


@pytest.mark.usefixtures("vendas_do_bruno")
def test_secao_vendas_do_mes_mais_recente(client: TestClient) -> None:
    secoes = client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]

    assert [s["id"] for s in secoes] == ["vendas"]
    vendas = secoes[0]
    # o topo é o do painel de Vendas (padrão M3.8)
    assert vendas["resumo"] == (
        "No ritmo atual, o mês fecha em R$ 4 mil, acima da meta de R$ 4 mil."
    )
    kpis = {k["rotulo"]: k for k in vendas["kpis"]}
    assert list(kpis) == [
        "Vendido até 15/09",
        "Meta do mês",
        "Projeção do mês",
        "Nova meta diária",
    ]
    assert all(k["telaDestino"] == "vendas" for k in kpis.values())
    # setembro/2026: 21 dias úteis (7/09 é feriado); até 15/09, 10
    assert kpis["Meta do mês"]["valor"]["valor"] == 4000
    assert kpis["Meta do mês"]["curto"] == "50,0% feito · faltam R$ 2 mil"
    # linha sem data e agosto ficam de fora
    vendido = kpis["Vendido até 15/09"]
    assert vendido["valor"]["valor"] == 2000
    assert vendido["curto"].startswith("meta até hoje R$ ")
    projecao = kpis["Projeção do mês"]
    assert projecao["valor"]["valor"] == 4200  # 200 por dia × 21
    assert projecao["curto"] == "meta R$ 4 mil"
    assert projecao["status"] == "saudavel"
    assert kpis["Nova meta diária"]["curto"] == "hoje vende R$ 200 por dia"

    # o andamento no lugar do velocímetro de vendas contra a meta
    assert vendas["estiloIndicadores"] == "linha"
    assert "vendas-meta" not in [i["id"] for i in vendas["indicadores"]]
    (andamento,) = vendas["cartoes"]
    assert andamento["tipo"] == "vgx-andamento"
    assert len(andamento["acumulado"]["dias"]) == 30
    assert andamento["acumulado"]["meta"][-1] == 4000


@pytest.mark.usefixtures("vendas_do_bruno")
def test_feriado_do_cliente_entra_nos_dias_uteis(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    admin_conn.execute(
        "insert into cfg.feriado (cliente_id, data, nome) values (%s, '2026-09-14', 'Teste')",
        (CLIENTE_B,),
    )
    [vendas] = client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]
    kpis = {k["rotulo"]: k for k in vendas["kpis"]}

    # 9 dias úteis passados, 20 no mês
    assert round(kpis["Projeção do mês"]["valor"]["valor"], 2) == 4444.44
    assert kpis["Nova meta diária"]["curto"] == "hoje vende R$ 222 por dia"


@pytest.mark.usefixtures("vendas_do_bruno")
def test_secao_custos_com_cmv_por_ramo(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    _custo_por_ramo(admin_conn)
    secoes = {s["id"]: s for s in client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]}

    custos = secoes["custos"]
    kpis = {k["rotulo"]: k for k in custos["kpis"]}
    # 1650 / 2000
    assert kpis["CMV do mês"]["valor"]["valor"] == 82.5
    assert kpis["Lucro bruto até 15/09"]["valor"]["valor"] == 350
    # total de agosto: 800 / 999
    assert kpis["CMV do mês"]["curto"].endswith("do mês anterior (80,1%)")
    assert kpis["CMV do mês"]["telaDestino"] == "resultado"
    assert custos["estiloIndicadores"] == "acelerador"
    [mercearia] = [i for i in custos["indicadores"] if i["id"] == "cmv-mercearia"]
    assert mercearia["nome"] == "CMV de mercearia"
    assert mercearia["periodos"]["mes"]["valor"]["valor"] == 85  # 850 / 1000
    assert mercearia["periodos"]["mes"]["status"] == "critico"  # +5 p.p.
    assert mercearia["tendencia"]["rotulos"] == ["ago-26", "set-26"]


def _custo_por_ramo(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> None:
    """Custo nas vendas de setembro do Bruno (vendas_do_bruno) e agosto no histórico."""
    # setembro: MERCEARIA 600+400 com custo 850; CONSTRUTORA 1000 com custo 800
    admin_conn.execute(
        """
        update mart.f_vendas_nilo_maia
           set "en_precus" = case _linha when 2 then 500 when 3 then 350 when 4 then 800 end,
               "en_ramo" = case _linha when 4 then 'CONSTRUTORA' else 'MERCEARIA' end
         where _cliente_id = %s and _linha in (2, 3, 4)
        """,
        (CLIENTE_B,),
    )
    # agosto, no histórico por ramo: MERCEARIA com CMV de 80%
    admin_conn.execute(
        """
        insert into mart.resumo_mensal
            (cliente_id, empresa_id, tabela, medida, dimensao, mes, valor, data_snapshot)
        values (%(c)s, null, %(t)s, 'faturado_ramo', 'MERCEARIA', %(ago)s, 1000, %(snap)s),
               (%(c)s, null, %(t)s, 'custo_ramo', 'MERCEARIA', %(ago)s, 800, %(snap)s),
               (%(c)s, null, %(t)s, 'custo', '', %(ago)s, 800, %(snap)s)
        """,
        {"c": CLIENTE_B, "t": "f_vendas_nilo_maia", "ago": "2026-08-01", "snap": "2026-10-11"},
    )


@pytest.mark.usefixtures("vendas_do_bruno")
def test_periodos_com_rotulos_curtos(client: TestClient) -> None:
    corpo = client.get(VISAO_GERAL, headers=auth(OID_B)).json()
    assert corpo["periodos"] == PERIODOS


@pytest.mark.usefixtures("vendas_do_bruno")
def test_sessao_lista_os_meses_com_venda_do_mais_recente(client: TestClient) -> None:
    # agosto e setembro no resumo da carga; outubro é o mês do snapshot (11/10)
    assert client.get(SESSAO, headers=auth(OID_B)).json()["periodos"] == [
        {
            "id": "2026-10",
            "rotulo": "Outubro de 2026",
            "dadosAte": "2026-10-11",
            "ano": 2026,
            "rotuloCurto": "Out",
        },
        {
            "id": "2026-09",
            "rotulo": "Setembro de 2026",
            "dadosAte": "2026-09-30",
            "ano": 2026,
            "rotuloCurto": "Set",
        },
        {
            "id": "2026-08",
            "rotulo": "Agosto de 2026",
            "dadosAte": "2026-08-31",
            "ano": 2026,
            "rotuloCurto": "Ago",
        },
    ]


@pytest.mark.usefixtures("vendas_do_bruno")
def test_visao_geral_de_mes_fechado(client: TestClient) -> None:
    corpo = client.get(VISAO_GERAL, params={"mes": "2026-08"}, headers=auth(OID_B)).json()

    assert corpo["periodos"] == PERIODOS
    # dadosAte continua o da última carga
    assert corpo["dadosAte"] == "2026-10-11"
    [vendas] = corpo["secoes"]
    assert vendas["resumo"] == "Agosto fechou em R$ 999, 99,9% da meta."
    kpis = {k["rotulo"]: k for k in vendas["kpis"]}
    # mês fechado: sem projeção nem nova meta; o vendido é o do mês inteiro
    assert list(kpis) == ["Vendido em agosto", "Meta do mês"]
    assert kpis["Vendido em agosto"]["valor"]["valor"] == 999
    assert kpis["Vendido em agosto"]["curto"] == "meta R$ 1 mil"


@pytest.mark.usefixtures("vendas_do_bruno")
def test_visao_geral_de_mes_fora_da_tabela_sai_do_resumo(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    # julho só no resumo da carga, fora da janela da tabela de vendas
    admin_conn.execute(
        """
        insert into mart.resumo_mensal
            (cliente_id, empresa_id, tabela, medida, mes, valor, data_snapshot)
        values (%(c)s, null, 'f_vendas_nilo_maia', 'faturado', '2026-07-01', 500, '2026-10-11'),
               (%(c)s, null, 'f_vendas_nilo_maia', 'pedidos', '2026-07-01', 5, '2026-10-11')
        """,
        {"c": CLIENTE_B},
    )
    corpo = client.get(VISAO_GERAL, params={"mes": "2026-07"}, headers=auth(OID_B)).json()

    [vendas] = corpo["secoes"]
    kpis = {k["rotulo"]: k for k in vendas["kpis"]}
    # fora da tabela de vendas, o painel não tem o mês: os kpis da seção, no formato novo;
    # sem meta em julho, só o faturado do mês inteiro
    assert list(kpis) == ["Faturado em julho"]
    assert kpis["Faturado em julho"]["valor"]["valor"] == 500
    assert kpis["Faturado em julho"]["curto"] == "vendas até 31/07"


def test_visao_geral_mes_fora_do_formato_422(client: TestClient) -> None:
    r = client.get(VISAO_GERAL, params={"mes": "2026-13"}, headers=auth(OID_A))
    assert r.status_code == 422


def test_visao_geral_mes_sem_dados_422(client: TestClient) -> None:
    r = client.get(VISAO_GERAL, params={"mes": "2025-01"}, headers=auth(OID_A))
    assert r.status_code == 422
    assert r.json() == {"detail": "Mês sem dados."}


@pytest.mark.usefixtures("vendas_do_bruno")
def test_faixas_do_farol_vem_de_cfg_parametro_cliente(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    admin_conn.execute(
        """
        insert into cfg.parametro_cliente (cliente_id, chave, valor, vigente_de)
        values (%s, 'farol.vendas_meta',
                '{"atencao": 120, "critico": 110, "min": 0, "max": 130}', '2026-01-01')
        """,
        (CLIENTE_B,),
    )
    [vendas] = client.get(VISAO_GERAL, params={"mes": "2026-08"}, headers=auth(OID_B)).json()[
        "secoes"
    ]
    # padrão M3.8: o velocímetro de vendas contra a meta sai com o andamento, e o status
    # dos kpis do topo segue as regras do manual (app/telas/regras_m38.py), não o parâmetro
    assert "vendas-meta" not in [i["id"] for i in vendas["indicadores"]]


@pytest.mark.usefixtures("vendas_do_bruno")
def test_secao_vendas_com_a_unica_unidade_marcada_e_a_de_todas(client: TestClient) -> None:
    # a tabela não tem unidade: entra na visão de todas, e marcar a única unidade da Beta é o
    # mesmo que marcar todas
    todas = client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]
    r = client.get(VISAO_GERAL, params={"unidades": EMPRESA_B1}, headers=auth(OID_B))
    assert todas
    assert r.json()["secoes"] == todas


@pytest.mark.usefixtures("vendas_do_bruno")
def test_secao_vendas_nao_vaza_para_outro_cliente(client: TestClient) -> None:
    assert client.get(VISAO_GERAL, headers=auth(OID_A)).json()["secoes"] == []


CAMINHOS_PJ = [
    "dataflow/dbo_f_vendas_teste_pj/dbo_f_vendas_teste_pj.parquet",
    "dataflow/dbo_f_vendas_agile_teste_pj/dbo_f_vendas_agile_teste_pj.parquet",
    "dataflow/dbo_f_metas_teste_pj/dbo_f_metas_teste_pj.parquet",
]
COLUNAS_PJ = (
    '{"data": "en_dataemissao", "valor": "en_valortotal", "custo": "en_custototal",'
    ' "pedido": "en_numpedido", "cliente": "en_codigocliente",'
    ' "produto": "en_codigoproduto", "abertura": "it_grupo"}'
)


@pytest.fixture
def vendas_pj_do_bruno(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    # Os números de vendas_do_bruno no formato da PJ Cortes: outras colunas (colunas_modelo)
    # e duas tabelas de vendas, a atual (setembro) e a de um sistema antigo (agosto). A
    # segunda tabela nasce aqui: a do sistema antigo da PJ saiu do mart na migration 42.
    admin_conn.execute(
        """
        create table mart.f_vendas_antigo_teste (like mart.f_vendas including defaults);
        select mart.preparar_tabela_dados('f_vendas_antigo_teste');
        """
    )
    admin_conn.execute(
        """
        insert into cfg.fonte_carga
            (cliente_id, tipo, caminho_bucket, ativo, tabela_destino, contem_dado_nominal,
             colunas_modelo)
        values (%(c)s, 'tabela', %(v)s, false, 'f_vendas', true, %(cols)s),
               (%(c)s, 'tabela', %(a)s, false, 'f_vendas_antigo_teste', true, %(cols)s),
               (%(c)s, 'tabela', %(m)s, false, 'f_metas_comercial', false, '{"data": "Data"}')
        """,
        {
            "c": CLIENTE_B,
            "v": CAMINHOS_PJ[0],
            "a": CAMINHOS_PJ[1],
            "m": CAMINHOS_PJ[2],
            "cols": COLUNAS_PJ,
        },
    )
    admin_conn.execute(
        """
        insert into mart.f_vendas
            (_linha, _cliente_id, "en_dataemissao", "en_codigocliente", "en_numpedido",
             "en_codigoproduto", "en_valortotal", "en_custototal", "it_grupo")
        values (1, %(c)s, '2026-09-01', 'C1', 'P1', 'X', 600, 500, 'BOVINOS'),
               (2, %(c)s, '2026-09-01', 'C1', 'P1', 'Y', 400, 350, 'BOVINOS'),
               (3, %(c)s, '2026-09-15', 'C2', 'P2', 'X', 1000, 800, 'SUINOS')
        """,
        {"c": CLIENTE_B},
    )
    admin_conn.execute(
        """
        insert into mart.f_vendas_antigo_teste
            (_linha, _cliente_id, "en_dataemissao", "en_codigocliente", "en_numpedido",
             "en_valortotal", "en_custototal", "it_grupo")
        values (1, %(c)s, '2026-08-28', 'C9', 'P0', 999, 800, 'BOVINOS')
        """,
        {"c": CLIENTE_B},
    )
    admin_conn.execute(
        """
        insert into mart.f_metas_comercial (_linha, _cliente_id, "Data", "Valor")
        values (1, %(c)s, '2026-08-01', 1000),
               (2, %(c)s, '2026-09-01', 4000)
        """,
        {"c": CLIENTE_B},
    )
    # histórico da carga: cada tabela grava o seu
    admin_conn.execute(
        """
        insert into mart.resumo_mensal
            (cliente_id, empresa_id, tabela, medida, mes, valor, data_snapshot)
        values (%(c)s, null, 'f_vendas_antigo_teste', 'faturado', '2026-08-01', 999,
                '2026-10-11'),
               (%(c)s, null, 'f_vendas', 'faturado', '2026-09-01', 2000, '2026-10-11')
        """,
        {"c": CLIENTE_B},
    )
    admin_conn.execute(
        """
        insert into cfg.parametro_cliente (cliente_id, chave, valor, vigente_de)
        values (%s, 'custos.abertura',
                '{"nome": "grupo", "descricao": "grupo de produto", "plural": "grupos"}',
                '2026-01-01')
        """,
        (CLIENTE_B,),
    )
    yield
    admin_conn.execute("delete from mart.resumo_mensal where cliente_id = %s", (CLIENTE_B,))
    admin_conn.execute("delete from cfg.parametro_cliente where cliente_id = %s", (CLIENTE_B,))
    for tabela in ("f_vendas", "f_metas_comercial"):
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_B,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_B, CAMINHOS_PJ),
    )
    admin_conn.execute("drop table mart.f_vendas_antigo_teste")


@pytest.mark.usefixtures("vendas_pj_do_bruno")
def test_vendas_com_colunas_da_pj_e_duas_tabelas(client: TestClient) -> None:
    secoes = {s["id"]: s for s in client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]}

    vendas = secoes["vendas"]
    kpis = {k["rotulo"]: k for k in vendas["kpis"]}
    assert kpis["Meta do mês"]["valor"]["valor"] == 4000
    # agosto, da tabela antiga, fica fora do mês
    assert kpis["Vendido até 15/09"]["valor"]["valor"] == 2000
    # os 13 meses do andamento: agosto vem da tabela antiga (as duas tabelas se somam)
    (andamento,) = vendas["cartoes"]
    assert andamento["mensal"]["rotulos"] == ["ago-26", "set-26"]
    assert andamento["mensal"]["real"] == [999, None]

    custos = secoes["custos"]
    assert custos["resumo"] == "Dados de setembro de 2026, por grupo de produto."
    nomes = {i["nome"] for i in custos["indicadores"]}
    assert all(n in {"CMV de bovinos", "CMV de suinos"} or n.startswith("Outros (") for n in nomes)
    assert custos["seletor"]["valor"] == "auto"


# --- Financeiro: próximos dias e contas a pagar lançadas ---------------------------------

CAMINHOS_TITULOS = [
    "dataflow/dbo_f_receitas_teste_vg/dbo_f_receitas_teste_vg.parquet",
    "dataflow/dbo_f_despesas_teste_vg/dbo_f_despesas_teste_vg.parquet",
]


@pytest.fixture
def titulos_do_bruno(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    # Bruno: última carga em 11/10/2026 ("hoje"). Janelas até 18/10, 26/10 e 10/11.
    admin_conn.execute(
        """
        insert into cfg.fonte_carga
            (cliente_id, tipo, caminho_bucket, ativo, tabela_destino, contem_dado_nominal)
        values (%(c)s, 'tabela', %(r)s, false, 'f_receitas', true),
               (%(c)s, 'tabela', %(p)s, false, 'f_despesas', true)
        """,
        {"c": CLIENTE_B, "r": CAMINHOS_TITULOS[0], "p": CAMINHOS_TITULOS[1]},
    )
    # a receber: 1.000 vence em 15/10 (7 dias) e 2.000 em 05/11 (30 dias)
    admin_conn.execute(
        """
        insert into mart.f_receitas
            (_linha, _cliente_id, "en_dataemissao", "en_datavencimento", "en_datapagamento",
             "en_valor")
        values (1, %(c)s, '2026-10-01', '2026-10-15', null, 1000),
               (2, %(c)s, '2026-10-01', '2026-11-05', null, 2000)
        """,
        {"c": CLIENTE_B},
    )
    # a pagar: 300 vence em 20/10 (15 dias); pago em setembro: 600 (a mediana paga)
    admin_conn.execute(
        """
        insert into mart.f_despesas
            (_linha, _cliente_id, "en_datemi", "en_datven", "en_datpag", "en_valor")
        values (1, %(c)s, '2026-10-01', '2026-10-20', null, 300),
               (2, %(c)s, '2026-09-01', '2026-09-10', '2026-09-10', 600)
        """,
        {"c": CLIENTE_B},
    )
    yield
    for tabela in ("f_receitas", "f_despesas"):
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_B,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_B, CAMINHOS_TITULOS),
    )


@pytest.mark.usefixtures("titulos_do_bruno")
def test_financeiro_com_proximos_dias_e_pagar_lancado(client: TestClient) -> None:
    secoes = {s["id"]: s for s in client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]}

    financeiro = secoes["financeiro"]
    # os prazos médios ficam no painel Receber e pagar
    assert financeiro["indicadores"] == []
    # sem série de inadimplência (os títulos são de outubro): só os dois cartões novos
    # padrão M3.8: a cascata vgx-janelas no lugar do próximos dias
    assert [c["tipo"] for c in financeiro["cartoes"]] == ["vgx-janelas", "pagar-lancado"]

    proximos, lancado = financeiro["cartoes"]
    assert proximos["janelaPadrao"] == 2
    assert lancado["telaDestino"] == "receber-pagar"
    assert [m["id"] for m in proximos["modos"]] == ["lancado", "projecao"]
    sete, quinze, trinta = proximos["janelas"]
    assert [j["ate"] for j in proximos["janelas"]] == ["até 18/10", "até 26/10", "até 10/11"]
    # 7 dias: nada a pagar; falta 600 × 7/30 = 140
    assert (sete["receber"]["valor"], sete["pagar"]["valor"]) == (1000, 0)
    assert sete["falta"]["valor"] == 140
    assert sete["fim"]["projecao"]["valor"]["valor"] == 860
    # nada recebido nos meses fechados: sem vendas novas
    assert sete["novas"]["valor"] == 0
    # 15 dias: 300 lançados = 600 × 15/30, nada falta
    assert (quinze["pagar"]["valor"], quinze["falta"]["valor"]) == (300, 0)
    assert quinze["fim"]["lancado"]["valor"]["valor"] == 700
    # 30 dias: falta 600 − 300
    assert (trinta["receber"]["valor"], trinta["falta"]["valor"]) == (3000, 300)
    assert trinta["fim"]["projecao"]["valor"]["valor"] == 2400
    assert [m["status"] for m in proximos["modos"]] == ["saudavel", "saudavel"]

    # 300 de 600: 50%, o limite de atenção
    assert lancado["percentual"]["valor"] == 50
    assert lancado["status"] == "atencao"
    assert lancado["nota"] == (
        "Faltam R$ 300 para chegar à mediana paga por mês (R$ 600, em setembro)."
    )
    (grupo,) = lancado["grupos"]
    assert [p["rotulo"] for p in grupo["pagos"]] == ["set"]
    assert grupo["proximos"]["falta"]["valor"]["valor"] == 300
    assert financeiro["resumo"] == (
        "Faltam lançar R$ 300 de contas a pagar; com a projeção, entram R$ 2 mil a mais do "
        "que saem nos próximos 30 dias."
    )
    # o KPI usa a mesma conta
    kpis = {k["rotulo"]: k for k in financeiro["kpis"]}
    assert kpis["A pagar, 30 dias"]["curto"] == "só o que está lançado: 50% da mediana paga"


@pytest.fixture
def grupos_do_bruno(
    titulos_do_bruno: None, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> Iterator[None]:
    # de-para com grupo de pagamento: compra de mercadoria em fornecedores, imobilizado em
    # capex e retirada de sócios fora dos grupos
    admin_conn.execute(
        """
        insert into cfg.conta_dre (cliente_id, conta, id_descritivo, descricao, grupo_pagamento)
        values (%(c)s, '100001', '120.01.01', 'Compra de mercadoria', 'fornecedores'),
               (%(c)s, '4043', '420.02.07', 'Imobilizado', 'capex'),
               (%(c)s, '900004', '210.01.01', 'Retirada de sócio', null)
        """,
        {"c": CLIENTE_B},
    )
    # os 300 a vencer e os 600 pagos de titulos_do_bruno são compra de mercadoria
    admin_conn.execute(
        "update mart.f_despesas set en_codigoplanocliente = '100001' where _cliente_id = %s",
        (CLIENTE_B,),
    )
    # capex: 200 pagos em setembro e 50 a vencer em 25/10; retirada: 1.000 pagos em setembro
    admin_conn.execute(
        """
        insert into mart.f_despesas
            (_linha, _cliente_id, "en_datemi", "en_datven", "en_datpag", "en_valor",
             "en_codigoplanocliente")
        values (3, %(c)s, '2026-09-01', '2026-09-15', '2026-09-15', 200, '4043'),
               (4, %(c)s, '2026-10-01', '2026-10-25', null, 50, '4043'),
               (5, %(c)s, '2026-09-01', '2026-09-20', '2026-09-20', 1000, '900004')
        """,
        {"c": CLIENTE_B},
    )
    yield
    admin_conn.execute("delete from cfg.conta_dre where cliente_id = %s", (CLIENTE_B,))


@pytest.mark.usefixtures("grupos_do_bruno")
def test_financeiro_pagar_lancado_por_grupo_de_pagamento(client: TestClient) -> None:
    secoes = {s["id"]: s for s in client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]}
    lancado = next(c for c in secoes["financeiro"]["cartoes"] if c["tipo"] == "pagar-lancado")

    assert lancado["rotuloGrupos"] == "Por grupo de pagamento"
    # custos fixos e dívida sem nada pago: fora do cartão
    assert [g["nome"] for g in lancado["grupos"]] == ["Fornecedores", "Capex"]
    fornecedores, capex = lancado["grupos"]
    assert (fornecedores["percentual"]["valor"], fornecedores["status"]) == (50, "atencao")
    assert capex["status"] is None
    assert capex["proximos"]["lancado"]["valor"]["valor"] == 50
    # o topo é a soma dos grupos (a retirada fica fora): 350 lançados contra 800
    assert lancado["percentual"]["valor"] == 43.75
    assert lancado["status"] == "critico"
    assert lancado["nota"] == "Faltam R$ 450: R$ 300 em fornecedores e R$ 150 em capex."
    assert lancado["explicacao"].endswith(
        "Ficam fora dos grupos R$ 1 mil pagos em setembro em contas sem grupo de pagamento no "
        "cadastro."
    )


# --- Custos: seletor "Linhas de custo" e PUT da escolha ----------------------------------


@pytest.fixture
def limpar_preferencias(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    yield
    admin_conn.execute("delete from cfg.parametro_cliente where chave like 'preferencia.%'")
    admin_conn.execute(
        "delete from seg.log_alteracao where tabela = 'cfg.parametro_cliente'"
        " and registro_id like '%preferencia.%'"
    )


def _custos(client: TestClient) -> dict[str, Any]:
    secoes = client.get(VISAO_GERAL, headers=auth(OID_B)).json()["secoes"]
    custos: dict[str, Any] = next(s for s in secoes if s["id"] == "custos")
    return custos


@pytest.mark.usefixtures("vendas_do_bruno", "limpar_preferencias")
def test_custos_com_a_escolha_salva(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    _custo_por_ramo(admin_conn)
    custos = _custos(client)
    # automático: MERCEARIA (850) não chega a 80% de 1.650; entra CONSTRUTORA (sem
    # histórico, sem velocímetro)
    assert custos["seletor"]["valor"] == "auto"
    assert [i["id"] for i in custos["indicadores"]] == ["cmv-mercearia"]

    admin_conn.execute(
        "insert into cfg.parametro_cliente (cliente_id, chave, valor, vigente_de)"
        " values (%s, 'preferencia.linhas-custo', to_jsonb('1'::text), '2026-01-01')",
        (CLIENTE_B,),
    )
    custos = _custos(client)
    assert custos["seletor"]["valor"] == "1"
    # CONSTRUTORA vai para Outros, que sem histórico também não tem velocímetro
    assert [i["id"] for i in custos["indicadores"]] == ["cmv-mercearia"]


@pytest.mark.usefixtures("limpar_preferencias")
def test_gestor_grava_a_escolha_do_cliente(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    assert client.put(PREFERENCIA, json={"valor": "2"}, headers=auth(OID_A)).status_code == 204
    # de novo no mesmo dia: troca a escolha de hoje
    assert client.put(PREFERENCIA, json={"valor": "auto"}, headers=auth(OID_A)).status_code == 204

    linhas = admin_conn.execute(
        "select cliente_id::text, valor from cfg.parametro_cliente"
        " where chave = 'preferencia.linhas-custo'"
    ).fetchall()
    assert linhas == [(CLIENTE_A, "auto")]
    log = admin_conn.execute(
        "select usuario_id::text, operacao, antes, depois from seg.log_alteracao"
        " where tabela = 'cfg.parametro_cliente' order by id"
    ).fetchall()
    assert log == [
        (USUARIO_A, "insert", None, {"valor": "2"}),
        (USUARIO_A, "update", {"valor": "2"}, {"valor": "auto"}),
    ]


@pytest.mark.usefixtures("limpar_preferencias")
def test_leitor_nao_grava_a_escolha(
    client: TestClient, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    r = client.put(PREFERENCIA, json={"valor": "2"}, headers=auth(OID_B))
    assert r.status_code == 403
    assert r.json() == {"detail": "Você não pode mudar esta escolha."}
    contagem = admin_conn.execute(
        "select count(*) from cfg.parametro_cliente where chave like 'preferencia.%'"
    ).fetchone()
    assert contagem == (0,)


def test_escolha_invalida_ou_desconhecida(client: TestClient) -> None:
    r = client.put(PREFERENCIA, json={"valor": "9"}, headers=auth(OID_A))
    assert (r.status_code, r.json()) == (422, {"detail": "Opção inválida."})
    r = client.put(f"{VISAO_GERAL}/preferencias/cores", json={"valor": "1"}, headers=auth(OID_A))
    assert (r.status_code, r.json()) == (404, {"detail": "Preferência não encontrada."})
    assert client.put(PREFERENCIA, json={"valor": "1"}).status_code == 401
