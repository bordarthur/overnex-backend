"""Família de uma tabela do mart pelo prefixo (app.core.tabelas.da_familia)."""

import pytest

from app.core.tabelas import da_familia


@pytest.mark.parametrize(
    ("tabela", "prefixo", "esperado"),
    [
        # sem sufixo: a tabela do DW compartilhado (migration 43)
        ("f_vendas", "f_vendas_", True),
        ("d_bitem", "d_bitem_", True),
        ("f_lancamentos_agrupados", "f_lancamentos_agrupados_", True),
        # com o sufixo de um cliente
        ("f_vendas_pj", "f_vendas_", True),
        ("f_pagas_pj", "f_pagas_", True),
        # parecido, mas de outra família
        ("f_vendasx", "f_vendas_", False),
        ("f_venda", "f_vendas_", False),
        ("f_meta_compras_pj_cortes", "f_metas_", False),
        ("f_metas_comercial", "f_metas_", True),
        # o prefixo mais curto pega o mais longo (como antes da migration 43)
        ("f_lancamentos_agrupados", "f_lancamentos_", True),
        ("f_orcamento_comercial_pj_cortes", "f_orcamento_", True),
        ("f_orcamento", "f_orcamento_", True),
    ],
)
def test_da_familia(tabela: str, prefixo: str, esperado: bool) -> None:
    assert da_familia(tabela, prefixo) is esperado


def test_varios_prefixos() -> None:
    fora = ("f_orcamento_comercial_", "f_orcamento_ticket_")
    assert da_familia("f_orcamento_ticket_pj_cortes", fora)
    assert not da_familia("f_orcamento", fora)
