"""Equipe comercial: códigos de vendedor que são canal (o e-commerce) e a legenda do farol do
"Indicadores por vendedor" — sem banco, com as leituras falsas de test_paineis_regras."""

from datetime import date
from typing import Any

import pytest

from app.telas.paineis import base, equipe
from tests import test_paineis_regras as regras
from tests.test_paineis_regras import CARGA, VENDEDORES, _ctx, _dados_equipe, _payload

CHAVE = equipe.PARAMETRO_FORA
# o fixture que troca as leituras do banco
leituras = regras.leituras


def test_fora_da_equipe_por_codigo_e_por_canal() -> None:
    vendedores = {
        **VENDEDORES,
        "900": base.Vendedor("900", "MARIA SOUSA", "E-COMMERCE", None),
    }
    assert equipe.fora_da_equipe({"codigos": ["4", " 7 ", 12]}, vendedores) == {"4", "7", "12"}
    # o canal sem diferença de maiúsculas, acento e espaços
    assert equipe.fora_da_equipe({"canais": ["e-commerce"]}, vendedores) == {"900"}
    assert equipe.fora_da_equipe({"canais": ["Atacado"], "codigos": ["900"]}, vendedores) == {
        "1",
        "900",
    }


@pytest.mark.parametrize(
    "valor", [None, [], "900", {"codigos": "900"}, {"canais": [None, ""]}, {"outra": ["1"]}]
)
def test_fora_da_equipe_parametro_invalido_nao_tira_ninguem(valor: Any) -> None:
    assert equipe.fora_da_equipe(valor, VENDEDORES) == frozenset()


def test_nomes_fora() -> None:
    assert equipe.nomes_fora(["10", "4"], VENDEDORES) == "Varejo (código 4) e código 10"


def _montar(
    leituras: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    pedidos: dict[str, str | None],
) -> dict[str, Any]:
    def ler_dados(conn: Any, ctx: Any, f: Any, mes: date, vend: Any, time: Any) -> Any:
        leituras["equipe"] = time
        return _dados_equipe()

    monkeypatch.setattr(equipe, "ler_dados", ler_dados)
    monkeypatch.setattr(equipe, "ler_carteiras", lambda *a: {})
    return _payload("equipe-comercial", equipe.montar(_ctx(), None, CARGA, pedidos))


def test_codigo_de_canal_sai_de_todos_os_cartoes(
    leituras: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    leituras[CHAVE] = {"codigos": ["4"]}
    corpo = _montar(leituras, monkeypatch, {})

    # a soma da equipe (clientes, margem, novos) e os cartões só com as pessoas
    assert leituras["equipe"] == ["1", "2", "3"]
    texto = str(corpo["cartoes"])
    assert "Diego" not in texto
    report = next(c for c in corpo["cartoes"] if c["id"] == "report-equipe")
    assert [x["celulas"][0]["valor"] for x in report["linhas"]] == [
        "Ana Ribeiro",
        "Elisa Rocha",
        "Bruno Lima",
    ]
    assert report["nota"] == (
        "Fora da tabela e da meta da equipe, por ser canal e não vendedor: Varejo (código 4). "
        "A venda e a meta entram no total da empresa e nos Canais da tela Vendas. Ficam fora "
        "da tabela os códigos de vendedor com venda no mês e sem meta: 99."
    )
    ritmo, projecao = corpo["destaques"][:2]
    assert ritmo["valor"].endswith("de 3")
    # a meta da equipe sem o código de fora: 1.000 + 800 + 600
    assert projecao["curto"] == "da meta de R$ 2 mil"
    assert "Não soma Varejo (código 4): é canal, não vendedor." in projecao["explicacao"]


def test_canal_de_fora_nao_vira_opcao_do_filtro(
    leituras: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    leituras[CHAVE] = {"canais": ["ATACADO"]}
    corpo = _montar(leituras, monkeypatch, {})

    canal = next(f for f in corpo["filtros"] if f["id"] == "canal")
    assert [o["rotulo"] for o in canal["opcoes"]] == ["Todos", "Varejo"]
    assert leituras["equipe"] == ["2", "3", "4"]


def test_sem_parametro_a_equipe_fica_como_antes(
    leituras: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpo = _montar(leituras, monkeypatch, {})
    assert leituras["equipe"] == ["1", "2", "3", "4"]
    projecao = corpo["destaques"][1]
    assert "Não soma" not in projecao["explicacao"]


def test_legenda_do_farol_no_indicadores_por_vendedor(
    leituras: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpo = _montar(leituras, monkeypatch, {})
    report = next(c for c in corpo["cartoes"] if c["id"] == "report-equipe")
    assert report["legenda"] == [
        {"nome": "No ritmo da meta (100% ou mais)", "marca": "quadrado-saudavel"},
        {"nome": "Perto da meta (90% a 100%)", "marca": "quadrado-atencao"},
        {"nome": "Abaixo da meta (abaixo de 90%)", "marca": "quadrado-critico"},
    ]
