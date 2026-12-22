"""GET /api/telas/compra-preco (CMP-02) contra o banco local: as vendas por produto e mês (com a
quantidade), o cadastro, as compras por fornecedor e as devoluções por produto e motivo.

Alfa (Ana; as duas unidades são Distribuidora no seed; carga de 12/10/2026), no formato da
PJ: a picanha vendida em out-25 (R$ 40 por kg, custo R$ 30) e em out-26 (R$ 42,40, custo
R$ 34), comprada do F1 a R$ 30 e a R$ 34; o frango só em out-26 (fora da lista, por não estar
no primeiro mês, mas no seletor); uma devolução de 3 meses e outra antiga, fora da janela.
"""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import CLIENTE_A, OID_A, auth

pytestmark = pytest.mark.db

TELA = "/api/telas/compra-preco"
PERFIL_ANA = "f1000000-0000-4000-8000-00000000000a"
TABELAS = ("f_vendas", "d_bitem", "f_compras", "d_fornecedor", "f_devolucao")
CAMINHOS = [f"dataflow/dbo_{t}_teste_preco/dbo_{t}_teste_preco.parquet" for t in TABELAS]
COLUNAS_VENDAS = (
    '{"data": "en_dataemissao", "valor": "en_valortotal", "custo": "en_custototal",'
    ' "produto": "en_codigoproduto"}'
)


@pytest.fixture
def precos_da_ana(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
    for tabela, caminho in zip(TABELAS, CAMINHOS, strict=True):
        admin_conn.execute(
            """
            insert into cfg.fonte_carga
                (cliente_id, tipo, caminho_bucket, ativo, tabela_destino, contem_dado_nominal,
                 colunas_modelo)
            values (%s, 'tabela', %s, false, %s, false, %s)
            """,
            (CLIENTE_A, caminho, tabela, COLUNAS_VENDAS if tabela == "f_vendas" else "{}"),
        )
    admin_conn.execute(
        """
        insert into mart.f_vendas
            (_linha, _cliente_id, "en_dataemissao", "en_codigoproduto", "en_quantidade",
             "en_valortotal", "en_custototal")
        values (1, %(c)s, '2025-10-05', 'P001', 100, 4000, 3000),
               (2, %(c)s, '2026-10-05', 'P001', 100, 4240, 3400),
               (3, %(c)s, '2026-08-10', 'P001', 50, 2100, 1650),
               (4, %(c)s, '2026-10-05', 'P002', 10, 150, 100),
               (5, %(c)s, '2025-09-30', 'P001', 999, 99999, 1)
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.d_bitem
            (_linha, _cliente_id, "en_codigoproduto", "en_nome", "en_grupo", "en_secao")
        values (1, %(c)s, 'P001', 'PICANHA', 'TRASEIRO', 'BOVINOS'),
               (2, %(c)s, 'P002', 'FRANGO', null, 'AVES')
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.f_compras
            (_linha, _cliente_id, "en_numpedido", "en_codigofornecedor", "en_dataemissao",
             "nf_codigoproduto", "nf_quantidade", "nf_custounitario")
        values (1, %(c)s, 'C1', 'F1', '2025-10-03', 'P001', 100, 30),
               (2, %(c)s, 'C2', 'F1', '2026-10-02', 'P001', 100, 34)
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.d_fornecedor (_linha, _cliente_id, "en_codigofornecedor", "en_fantasia")
        values (1, %s, 'F1', 'FRIGORIFICO BOI BOM')
        """,
        (CLIENTE_A,),
    )
    admin_conn.execute(
        """
        insert into mart.f_devolucao
            (_linha, _cliente_id, "en_dataemissao", "en_codigoproduto", "en_quantidade",
             "en_valortotal", "en_motivo")
        values (1, %(c)s, '2026-09-20', 'P001', 5, 300, 'AVARIA'),
               (2, %(c)s, '2026-01-10', 'P001', 50, 9999, 'AVARIA')
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        "insert into cfg.cliente_tela (cliente_id, codigo_tela, ligada)"
        " values (%s, 'CMP-02', true)",
        (CLIENTE_A,),
    )
    admin_conn.execute(
        "insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal)"
        " values (%s, 'CMP-02', false)",
        (PERFIL_ANA,),
    )
    yield
    admin_conn.execute("delete from cfg.perfil_tela where codigo_tela = 'CMP-02'")
    admin_conn.execute("delete from cfg.cliente_tela where codigo_tela = 'CMP-02'")
    for tabela in TABELAS:
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_A,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_A, CAMINHOS),
    )


@pytest.mark.usefixtures("precos_da_ana")
def test_compra_preco_monta_com_os_dados_do_banco(client: TestClient) -> None:
    assert "CMP-02" in client.get("/api/sessao", headers=auth(OID_A)).json()["telas"]

    r = client.get(TELA, headers=auth(OID_A))

    assert r.status_code == 200
    corpo = r.json()
    # o seletor: todas, as duas seções e os itens vendidos na janela, com a família no `sub`
    opcoes = corpo["filtros"][0]["opcoes"]
    assert [(o["id"], o["grupo"]) for o in opcoes] == [
        ("todas", "secao"),
        ("bovinos", "secao"),
        ("aves", "secao"),
        ("P001", "item"),
        ("P002", "item"),
    ]
    assert [o["sub"] for o in opcoes[3:]] == ["Bovinos · Traseiro", "Aves"]
    cartoes = {c["id"]: c for c in corpo["cartoes"]}
    (picanha,) = cartoes["itens"]["linhas"]
    # custo 30 → 34 por kg; preço 40 → 42,40 (a venda de 30/09/2025 fica fora da série)
    assert picanha["celulas"][1]["valor"]["valor"] == pytest.approx(13.33, abs=0.01)
    assert picanha["celulas"][2]["valor"]["valor"] == 6
    assert picanha["celulas"][5]["valor"] == "Frigorifico boi bom"
    (compra,) = picanha["abre"]["blocos"][0]["linhas"]
    # o volume é de 12 meses (nov-25 a out-26); out-25 entra só na comparação do custo
    assert compra["sub"] == "0,1 t · custo +13,3%"
    # devoluções de 3 meses: 300 contra 6.340 vendidos (agosto e outubro) = 4,7%
    devolucao = cartoes["devolucoes-produto"]["linhas"][0]
    assert devolucao["celulas"][1]["valor"]["valor"] == 300
    # padrão M3.8: a cor no número, sem fundo
    assert devolucao["celulas"][2]["tom"] == "atencao"

    item = client.get(TELA, params={"recorte": "P001"}, headers=auth(OID_A)).json()
    assert item["cartoes"][0]["graficos"][0]["grafico"]["modo"] == "reais"

    # o frango, vendido só no mês da carga: a série que existe, sem variação
    frango = client.get(TELA, params={"recorte": "P002"}, headers=auth(OID_A)).json()["cartoes"][0]
    assert frango["id"] == "preco-custo"
    assert len(frango["graficos"][0]["grafico"]["pontos"]) == 1
    assert frango["rodape"][0]["texto"] == "Frango: falta base para comparar os 12 meses."
    assert "status" not in frango
