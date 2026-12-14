"""Família de uma tabela de dados do mart, pelo prefixo do nome.

As telas acham as tabelas do cliente pelo prefixo (`f_vendas_`, `d_bitem_`…). Desde a
migration 43, as tabelas que juntam todos os clientes do DW não têm sufixo (`mart.f_vendas`,
`mart.d_bitem`), e as de um cliente só continuam com o dele (`mart.f_pagas_pj`). As duas são
da família: o nome igual ao prefixo sem o "_" do fim, ou que começa com o prefixo.
"""

from collections.abc import Iterable


def da_familia(tabela: str, prefixo: str | Iterable[str]) -> bool:
    """`tabela` é da família de `prefixo` (ou de algum dos prefixos): 'f_vendas' e
    'f_vendas_pj' são de 'f_vendas_'; 'f_vendasx' não é."""
    prefixos = (prefixo,) if isinstance(prefixo, str) else prefixo
    return any(tabela == p.removesuffix("_") or tabela.startswith(p) for p in prefixos)
