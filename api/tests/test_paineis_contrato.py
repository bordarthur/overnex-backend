"""Contrato dos painéis comerciais — sem banco."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.telas.paineis.contrato import CartaoTabela, CartoesDemo, PainelPayload
from app.telas.paineis.router import DEMO, demo, demo_variante


@pytest.mark.parametrize(
    "tela",
    [
        "vendas",
        "equipe-comercial",
        "clientes",
        # sem o "ordenacao": null da fixture do front (ausente vale o mesmo)
        "carteira",
        "resultado",
        "receber-pagar",
        "fluxo-caixa",
        "pessoas",
        # a do Estoque é do back (tests/estoque_demo.py), para o front copiar
        "estoque",
        # sem os "negrito": false da fixture do front (ausente vale o mesmo)
        "compras",
        # sem o "ordenacao": null e os "rotular": false da fixture do front
        "compra-preco",
        "logistica",
    ],
)
def test_fixture_do_front_valida_e_volta_igual(tela: str) -> None:
    # demo/<tela>.json é cópia da fixture do front: se o contrato Pydantic divergir do
    # TypeScript (src/contracts/painel.ts), a validação ou a ida e volta quebram aqui.
    original = json.loads((DEMO / f"{tela}.json").read_text("utf-8"))
    payload = demo(tela)  # type: ignore[arg-type]

    assert payload.tela == tela
    assert payload.model_dump(mode="json", by_alias=True, exclude_defaults=True) == original


@pytest.mark.parametrize(
    ("tela", "filtro", "valor"),
    [
        ("logistica", "devolucao", "motoristas"),
        ("fluxo-caixa", "projecao", "provisoes"),
        ("compra-preco", "recorte", "paleta"),
    ],
)
def test_variante_do_front_valida_e_volta_igual(tela: str, filtro: str, valor: str) -> None:
    # demo/<tela>-<filtro>-<valor>.json: os cartões que mudam com o filtro (cópia da fixture)
    original = json.loads((DEMO / f"{tela}-{filtro}-{valor}.json").read_text("utf-8"))
    cartoes = demo_variante(tela, filtro, valor)  # type: ignore[arg-type]

    assert cartoes is not None
    assert CartoesDemo.dump_python(cartoes, mode="json", by_alias=True, exclude_defaults=True) == (
        original
    )
    assert demo_variante("logistica", "devolucao", "rotas") is None


def _textos(valor: Any) -> list[str]:
    """Os valores em texto do JSON, sem as chaves."""
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return [valor] if isinstance(valor, str) else []


@pytest.mark.parametrize("tela", ["clientes", "carteira"])
def test_curva_abc_nao_cita_a_cor_do_desenho(tela: str) -> None:
    # a cor de cada curva é do front: o texto diz "a curva A", sem cor
    cartoes = json.loads((DEMO / f"{tela}.json").read_text("utf-8"))["cartoes"]
    abc = next(c for c in cartoes if c["tipo"] == "cl-abc")
    assert "(a curva A)" in abc["explicacaoSimples"]
    assert "(a curva C)" in abc["explicacaoSimples"]
    assert "cinza" not in " ".join(_textos(abc))


def test_clientes_fala_em_pedidos() -> None:
    # tarefa 18696: na tela, "pedido"; "atendimentos" fica só nas chaves do contrato
    original = json.loads((DEMO / "clientes.json").read_text("utf-8"))
    assert [t for t in _textos(original) if "atendimento" in t.lower()] == []


def test_tipo_de_cartao_desconhecido_recusado() -> None:
    original = json.loads((DEMO / "vendas.json").read_text("utf-8"))
    original["cartoes"][0]["tipo"] = "pizza"
    with pytest.raises(ValidationError):
        PainelPayload.model_validate(original)


def test_largura_fora_da_grade_recusada() -> None:
    with pytest.raises(ValidationError):
        CartaoTabela.model_validate(
            {"id": "x", "tipo": "tabela", "largura": 9, "titulo": "X", "colunas": [], "linhas": []}
        )
