"""GET /api/telas/carteira (COM-04) contra o banco local: as consultas de vendas, cadastro de
clientes, vendedores e devoluções, a janela de 12 meses e o vendedor da última venda.

Alfa (Ana; as duas unidades são Distribuidora no seed; carga de 12/10/2026), no formato da
PJ: o Mercantil Aurora (no cadastro, com cidade e vendedor) compra a cada 10 dias até 07/09 e
fica 3,5 vezes o ciclo sem comprar; o C2 (sem cadastro) comprou em 01/10 e 10/10, e a venda
dele de 2025 fica fora dos 12 meses; uma venda sem cliente fica fora da análise.
"""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import CLIENTE_A, OID_A, auth

pytestmark = pytest.mark.db

CARTEIRA = "/api/telas/carteira"
PERFIL_ANA = "f1000000-0000-4000-8000-00000000000a"
TABELAS = ("f_vendas", "d_cliente", "d_vendedor", "f_devolucao")
CAMINHOS = [f"dataflow/dbo_{t}_teste_carteira/dbo_{t}_teste_carteira.parquet" for t in TABELAS]
COLUNAS_VENDAS = (
    '{"data": "en_dataemissao", "valor": "en_valortotal", "custo": "en_custototal",'
    ' "pedido": "en_numpedido", "cliente": "en_codigocliente", "produto": "en_codigoproduto"}'
)


@pytest.fixture
def carteira_da_ana(admin_conn: psycopg.Connection[tuple[Any, ...]]) -> Iterator[None]:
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
            (_linha, _cliente_id, "en_dataemissao", "en_numpedido", "en_codigoproduto",
             "en_codigocliente", "en_valortotal", "en_custototal", "en_codigovendedor",
             "it_grupo")
        values (1, %(c)s, '2026-08-08', 'A1', 'P1', 'C1', 1000, 700, 'V1', 'BOVINOS'),
               (2, %(c)s, '2026-08-18', 'A2', 'P1', 'C1', 1000, 700, 'V1', 'BOVINOS'),
               (3, %(c)s, '2026-08-28', 'A3', 'P1', 'C1', 1000, 700, 'V1', 'BOVINOS'),
               (4, %(c)s, '2026-09-07', 'A4', 'P1', 'C1', 1000, 700, 'V1', 'AVES'),
               (5, %(c)s, '2026-10-01', 'B1', 'P1', 'C2', 500, 400, 'V1', 'AVES'),
               (6, %(c)s, '2026-10-10', 'B2', 'P1', 'C2', 500, 400, 'V2', 'AVES'),
               (7, %(c)s, '2025-09-01', 'B0', 'P1', 'C2', 99999, 1, 'V1', 'AVES'),
               (8, %(c)s, '2026-10-05', 'X1', 'P1', null, 300, 200, 'V1', 'AVES')
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.d_cliente
            (_linha, _cliente_id, "en_codigocliente", "en_fantasia", "en_cidade", "ven_codigo")
        values (1, %s, 'C1', 'MERCANTIL AURORA', 'FORTALEZA', 'V1')
        """,
        (CLIENTE_A,),
    )
    admin_conn.execute(
        """
        insert into mart.d_vendedor (_linha, _cliente_id, "en_codigovendedor", "en_nome")
        values (1, %(c)s, 'V1', 'ANA PAULA'), (2, %(c)s, 'V2', 'BRUNO')
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        """
        insert into mart.f_devolucao
            (_linha, _cliente_id, "en_dataemissao", "en_codigocliente", "en_valortotal",
             "en_motivo", "en_numdocumento")
        values (1, %(c)s, '2026-09-20', 'C1', 150, 'AVARIA', 'D1'),
               (2, %(c)s, '2026-09-21', 'C1', 50, 'PEDIDO ERRADO', 'D2'),
               (3, %(c)s, '2026-01-01', 'C1', 9999, 'AVARIA', 'D0')
        """,
        {"c": CLIENTE_A},
    )
    admin_conn.execute(
        "insert into cfg.cliente_tela (cliente_id, codigo_tela, ligada)"
        " values (%s, 'COM-04', true)",
        (CLIENTE_A,),
    )
    # mostra clientes e vendedores: o perfil precisa ver dado nominal
    admin_conn.execute(
        "insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal)"
        " values (%s, 'COM-04', true)",
        (PERFIL_ANA,),
    )
    yield
    admin_conn.execute("delete from cfg.perfil_tela where codigo_tela = 'COM-04'")
    admin_conn.execute("delete from cfg.cliente_tela where codigo_tela = 'COM-04'")
    for tabela in TABELAS:
        admin_conn.execute(
            f"delete from mart.{tabela} where _cliente_id = %s",  # noqa: S608
            (CLIENTE_A,),
        )
    admin_conn.execute(
        "delete from cfg.fonte_carga where cliente_id = %s and caminho_bucket = any(%s)",
        (CLIENTE_A, CAMINHOS),
    )


@pytest.mark.usefixtures("carteira_da_ana")
def test_carteira_monta_com_os_dados_do_banco(client: TestClient) -> None:
    assert "COM-04" in client.get("/api/sessao", headers=auth(OID_A)).json()["telas"]

    r = client.get(CARTEIRA, headers=auth(OID_A))

    assert r.status_code == 200
    corpo = r.json()
    cartoes = {c["id"]: c for c in corpo["cartoes"]}
    # os dois clientes compraram nos últimos 90 dias
    assert corpo["destaques"][0]["valor"]["valor"] == 2
    segmento = cartoes["clientes-segmento"]
    assert segmento["total"] == 2
    c1, c2 = segmento["linhas"]
    # a venda de 2025 ficou de fora dos 12 meses
    assert (c2["id"], c2["celulas"][2]["valor"]["valor"]) == ("C2", 1000)
    # sem cadastro: o código e o vendedor da última venda
    assert (c2["celulas"][0]["valor"], c2["celulas"][6]["valor"]) == ("Cliente C2", "Bruno")
    assert (c1["celulas"][0]["valor"], c1["celulas"][0]["sub"]) == ("Mercantil aurora", "Fortaleza")
    assert c1["celulas"][6]["valor"] == "Ana Paula"
    # margem de 30% e ciclo de 10 dias
    assert c1["celulas"][3]["valor"]["valor"] == 30
    assert c1["celulas"][4]["sub"] == "ciclo de 10 dias"

    # 35 dias sem comprar com ciclo de 10: ligar hoje
    (atrasado,) = cartoes["sem-comprar"]["linhas"]
    assert atrasado["id"] == "C1"
    assert atrasado["chaves"]["prioridade"] == "hoje"
    assert atrasado["celulas"][2]["valor"]["valor"] == 3.5
    numeros = atrasado["abre"]["numeros"]
    assert numeros[2]["contexto"] == "compra principalmente bovinos"

    # devoluções de 3 meses: 200 contra 4.000 comprados = 5%
    (devolucao,) = cartoes["devolucoes-cliente"]["linhas"]
    assert devolucao["celulas"][1]["valor"]["valor"] == 200
    assert (devolucao["celulas"][2]["valor"]["valor"], devolucao["celulas"][2]["fundo"]) == (
        5,
        "critico",
    )
    assert devolucao["celulas"][3]["valor"]["valor"] == 2
    assert devolucao["celulas"][4]["valor"] == "Avaria"
    # a venda sem cliente (300 de 5.300) pesa mais de 1%: o aviso diz
    assert "não identificam o cliente" in corpo["aviso"]["texto"][0]["texto"]

    # a lista em páginas: a busca e o segmento sobre a carteira inteira
    linhas = f"{CARTEIRA}/cartoes/clientes-segmento/linhas"
    r = client.get(linhas, headers=auth(OID_A), params={"busca": "aurora"})
    assert r.status_code == 200
    assert (r.json()["total"], [x["id"] for x in r.json()["linhas"]]) == (1, ["C1"])
    seg_c2 = c2["chaves"]["segmento"]
    r = client.get(linhas, headers=auth(OID_A), params={"filtro": f"segmento:{seg_c2}"})
    assert "C2" in [x["id"] for x in r.json()["linhas"]]
