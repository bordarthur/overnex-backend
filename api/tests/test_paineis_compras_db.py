"""GET /api/telas/compras (CMP-01) contra o banco local: as consultas de compras (por
fornecedor e produto, por mês, o trânsito e o prazo), das vendas de 3 meses e do cadastro de
fornecedores, com o estoque do Estoque.

Alfa (Ana; as duas unidades são Distribuidora no seed; carga de 12/10/2026): o estoque é o do
seed (P001 com 135 a R$ 30, P002 com 40 a R$ 10), e as compras, vendas e cadastros vêm no
formato da PJ. A compra de 2025 fica fora dos 12 meses; o pedido de 05/10 ainda não foi
recebido (em trânsito).
"""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import CLIENTE_A, OID_A, auth

pytestmark = pytest.mark.db

COMPRAS = "/api/telas/compras"
PERFIL_ANA = "f1000000-0000-4000-8000-00000000000a"
TABELAS = ("f_compras", "f_vendas", "d_bitem", "d_fornecedor")
CAMINHOS = [f"dataflow/dbo_{t}_teste_compras/dbo_{t}_teste_compras.parquet" for t in TABELAS]
COLUNAS_VENDAS = (
    '{"data": "en_dataemissao", "valor": "en_valortotal", "custo": "en_custototal",'
    ' "produto": "en_codigoproduto"}'
)


@pytest.fixture
def compras_da_ana(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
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
        insert into mart.f_compras
            (_linha, _cliente_id, "en_numrecebimento", "en_numpedido", "en_codigofornecedor",
             "en_dataemissao", "en_datavencimento", "nf_codigoproduto", "nf_quantidade",
             "nf_custounitario")
        values (1, %(c)s, 'R1', 'C1', 'F1', '2026-09-01', '2026-09-19', 'P001', 100, 30),
               (2, %(c)s, null, 'C2', 'F1', '2026-10-05', '2026-10-23', 'P001', 50, 30),
               (3, %(c)s, 'R3', 'C3', 'F2', '2026-08-10', '2026-08-24', 'P002', 200, 10),
               (4, %(c)s, 'R4', 'C4', 'F2', '2026-07-20', '2026-08-03', 'P002', 100, 10),
               (5, %(c)s, 'R0', 'C0', 'F1', '2025-09-01', '2025-09-19', 'P001', 1000, 30)
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.f_vendas
            (_linha, _cliente_id, "en_dataemissao", "en_codigoproduto", "en_valortotal",
             "en_custototal")
        values (1, %(c)s, '2026-09-15', 'P001', 3600, 2160),
               (2, %(c)s, '2026-09-01', 'P002', 3000, 2400)
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.d_bitem
            (_linha, _cliente_id, "en_codigoproduto", "en_nome", "en_grupo", "en_secao",
             "en_custounitario")
        values (1, %(c)s, 'P001', 'PICANHA', 'CORTES NOBRES', 'BOVINOS', 30),
               (2, %(c)s, 'P002', 'FRANGO', 'AVES INTEIRAS', 'AVES', 10)
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.d_fornecedor (_linha, _cliente_id, "en_codigofornecedor", "en_fantasia")
        values (1, %(c)s, 'F1', 'FRIGORIFICO BOI BOM'), (2, %(c)s, 'F2', 'AVICOLA SERTAO')
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        "insert into cfg.cliente_tela (cliente_id, codigo_tela, ligada)"
        " values (%s, 'CMP-01', true)",
        (CLIENTE_A,),
    )
    admin_conn.execute(
        "insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal)"
        " values (%s, 'CMP-01', false)",
        (PERFIL_ANA,),
    )
    yield
    admin_conn.execute("delete from cfg.perfil_tela where codigo_tela = 'CMP-01'")
    admin_conn.execute("delete from cfg.cliente_tela where codigo_tela = 'CMP-01'")
    for tabela in TABELAS:
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_A,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_A, CAMINHOS),
    )


@pytest.mark.usefixtures("compras_da_ana")
def test_compras_monta_com_os_dados_do_banco(client: TestClient) -> None:
    assert "CMP-01" in client.get("/api/sessao", headers=auth(OID_A)).json()["telas"]

    r = client.get(COMPRAS, headers=auth(OID_A))

    assert r.status_code == 200
    corpo = r.json()
    # topo no padrão M3.8: os cartões pequenos em `destaques`, sem `kpis`
    assert corpo["kpis"] == []
    topo = {k["rotulo"]: k for k in corpo["destaques"]}
    # outubro: só o pedido de 05/10 (50 × 30), que também é o em trânsito
    assert topo["Comprado até 12/10"]["valor"]["valor"] == 1500
    assert topo["Em trânsito"]["valor"]["valor"] == 1500
    # a mediana de julho, agosto e setembro: 2.000; 1.500 fica 25% abaixo
    assert topo["Comprado até 12/10"]["curto"] == "mediana R$ 2 mil"
    assert topo["Comprado até 12/10"]["delta"] == "−25%"
    # prazo dos 3 meses: (18 × 4.500 + 14 × 3.000) ÷ 7.500 = 16,4
    assert topo["Prazo de pagamento"]["valor"]["valor"] == 16
    assert topo["Prazo de pagamento"]["curto"] == "nas compras dos últimos 3 meses"

    cartoes = {c["id"]: c for c in corpo["cartoes"]}
    pareto = cartoes["concentracao"]
    # a compra de 2025 ficou fora: F1 com 4.500, F2 com 3.000
    assert [(i["nome"], i["valor"]) for i in pareto["itens"]] == [
        ("Frigorifico boi bom", 4500),
        ("Avicola sertao", 3000),
    ]
    assert pareto["itens"][0]["sub"] == "bovinos"

    # o frango: 2.400 de custo em 92 dias × (2 de entrega + 15) − 400 de estoque
    sugestao = cartoes["sugestao"]
    frango = next(x for x in sugestao["linhas"] if x["id"] == "P002")
    assert frango["celulas"][7]["valor"]["valor"] == pytest.approx(2400 / 92 * 17 - 400, abs=0.01)
    assert frango["celulas"][8]["valor"] == "27/10"
    pedido = frango["abre"]["blocos"][1]["linhas"]
    assert (pedido[0]["valor"], pedido[1]["valor"]) == ("Avicola sertao", "14 dias")
    # a picanha tem estoque e trânsito de sobra
    picanha = next(x for x in sugestao["linhas"] if x["id"] == "P001")
    assert picanha["celulas"][3]["valor"]["valor"] == 1500
    assert picanha["celulas"][7]["tom"] == "apagado"
