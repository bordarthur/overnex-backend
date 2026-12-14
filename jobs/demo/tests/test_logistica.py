"""Logística da demo: cada entrega é um pedido de venda, as cargas batem com os pedidos, os
códigos existem nos cadastros e os números do painel ficam numa faixa plausível."""

from collections import defaultdict
from datetime import date, timedelta
from functools import cache
from typing import Any

from demo.calendario import util
from demo.gerar import gerar
from demo.logistica import seguinte_util

HOJE = date(2026, 11, 25)


@cache
def tabelas(hoje: date) -> dict[str, list[dict[str, Any]]]:
    return {nome: t.to_pylist() for nome, t in gerar(hoje).items()}


def test_cada_entrega_e_um_pedido_de_venda() -> None:
    t = tabelas(HOJE)
    vendas = {v["en_numpedido"]: v for v in t["f_vendas"]}
    pedidos = [e["en_numpedido"] for e in t["f_entregas"]]
    assert len(pedidos) == len(set(pedidos))
    assert set(pedidos) <= set(vendas)
    for e in t["f_entregas"]:
        v = vendas[e["en_numpedido"]]
        assert e["en_datapedido"] == v["en_dataemissao"]
        assert e["en_codigocliente"] == v["en_codigocliente"]
        assert e["EMPRESA"] == v["EMPRESA"]


def test_datas_da_entrega() -> None:
    for e in tabelas(HOJE)["f_entregas"]:
        assert e["en_datapedido"] < e["en_datasaida"] <= e["en_datachegada"] < HOJE
        assert util(e["en_datasaida"])


def test_carga_soma_os_pedidos() -> None:
    cargas: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in tabelas(HOJE)["f_entregas"]:
        cargas[e["en_numcarga"]].append(e)
    for linhas in cargas.values():
        primeira = linhas[0]
        for campo in ("en_datasaida", "en_codigoveiculo", "en_codigomotorista", "en_nomerota"):
            assert {x[campo] for x in linhas} == {primeira[campo]}
        assert abs(sum(x["en_pesopedido"] for x in linhas) - primeira["en_pesocarga"]) < 0.01
        assert abs(sum(x["en_valorpedido"] for x in linhas) - primeira["en_valorcarga"]) < 0.01


def test_codigos_nos_cadastros() -> None:
    t = tabelas(HOJE)
    rotas = {r["en_nomerota"] for r in t["d_rotas"]}
    veiculos = {v["en_codigoveiculo"] for v in t["d_veiculos"]}
    motoristas = {m["en_codigomotorista"] for m in t["d_motorista"]}
    clientes = {c["en_codigocliente"] for c in t["d_cliente"]}
    for e in t["f_entregas"]:
        assert e["en_nomerota"] in rotas
        assert e["en_codigoveiculo"] in veiculos
        assert e["en_codigomotorista"] in motoristas
        assert e["en_codigocliente"] in clientes


def test_numeros_plausiveis_nos_ultimos_30_dias() -> None:
    inicio = HOJE - timedelta(days=30)
    ultimas = [e for e in tabelas(HOJE)["f_entregas"] if e["en_datasaida"] >= inicio]
    no_prazo = sum(1 for e in ultimas if e["en_datachegada"] <= seguinte_util(e["en_datapedido"]))
    assert 0.7 < no_prazo / len(ultimas) < 0.95
    cargas = {e["en_numcarga"]: e for e in ultimas}.values()
    ocupacao = [c["en_pesocarga"] / c["en_capacidade"] for c in cargas]
    assert 0.6 < sum(ocupacao) / len(ocupacao) < 0.95
    sobrecarga = sum(1 for o in ocupacao if o > 1)
    assert 0 < sobrecarga < 0.25 * len(ocupacao)


def test_passado_nao_muda() -> None:
    antes = {e["en_numpedido"]: e for e in tabelas(HOJE)["f_entregas"]}
    depois = {e["en_numpedido"]: e for e in tabelas(HOJE + timedelta(days=7))["f_entregas"]}
    assert set(antes) <= set(depois)
    # a mesma saída, rota e pedido; a carga pode ganhar pedidos que ainda não tinham chegado
    for numero, e in antes.items():
        d = depois[numero]
        assert (d["en_datasaida"], d["en_nomerota"]) == (e["en_datasaida"], e["en_nomerota"])
