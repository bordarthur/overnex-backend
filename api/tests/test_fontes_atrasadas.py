"""Aviso de fonte atrasada no topo das telas (auditoria de 16/12/2026, OV-03) — sem banco.

A data do topo (`dadosAte`) é o corte mais recente entre as fontes do cliente; com uma fonte
para trás (carga parcial ou ainda rodando), a tela que a lê avisa, e a que não lê, não.
"""

from datetime import UTC, date, datetime

from app.admin import catalogo
from app.telas.fontes_da_tela import USA
from app.telas.moldura import FonteAtrasada, UltimaCarga, aviso_de_atraso, carga_da_linha

HOJE = date(2026, 12, 16)
ONTEM = date(2026, 12, 15)


def _carga(*atrasadas: tuple[str, date]) -> UltimaCarga:
    return UltimaCarga(
        data_snapshot=HOJE,
        fim=datetime(2026, 12, 16, 12, 30, tzinfo=UTC),
        atrasadas=tuple(FonteAtrasada(t, d) for t, d in atrasadas),
    )


def test_sem_atraso_sem_aviso() -> None:
    assert aviso_de_atraso(_carga(), USA["vendas"]) is None
    assert aviso_de_atraso(None, USA["vendas"]) is None


def test_tela_que_le_a_fonte_atrasada_avisa_e_a_outra_nao() -> None:
    carga = _carga(("f_despesas", ONTEM))
    assert aviso_de_atraso(carga, USA["receber-pagar"]) == (
        "Contas a pagar até 15/12/2026; o resto até 16/12/2026. A próxima carga completa atualiza."
    )
    # Vendas não lê o contas a pagar: avança sozinha
    assert aviso_de_atraso(carga, USA["vendas"]) is None


def test_varias_fontes_juntas_por_data() -> None:
    carga = _carga(
        ("f_despesas", ONTEM),
        ("f_receitas_pj", ONTEM),
        ("f_fluxo", date(2026, 12, 14)),
    )
    assert aviso_de_atraso(carga, USA["fluxo-caixa"]) == (
        # na ordem das fontes (o SQL as manda por nome de tabela)
        "Fluxo de caixa até 14/12/2026; contas a pagar e contas a receber até 15/12/2026; "
        "o resto até 16/12/2026. A próxima carga completa atualiza."
    )


def test_lancamentos_agrupados_tem_nome_proprio() -> None:
    carga = _carga(("f_lancamentos_agrupados_pj", ONTEM))
    assert aviso_de_atraso(carga, USA["resultado"]) == (
        "Lançamentos da DRE até 15/12/2026; o resto até 16/12/2026. "
        "A próxima carga completa atualiza."
    )


def test_carga_da_linha_le_as_atrasadas_do_json() -> None:
    linha = {
        "data_snapshot": HOJE,
        "fim": None,
        # json_agg do Postgres: a data chega como texto
        "atrasadas": [{"tabela": "f_estoque", "data": "2026-12-15"}],
    }
    carga = carga_da_linha(linha)
    assert carga is not None
    assert carga.atrasadas == (FonteAtrasada("f_estoque", ONTEM),)
    # sem a coluna (linha antiga de teste) ou lista vazia: nenhuma atrasada
    sem = carga_da_linha({"data_snapshot": HOJE, "fim": None})
    assert sem is not None
    assert sem.atrasadas == ()


def test_a_carga_com_atraso_muda_a_chave_do_cache() -> None:
    # a fonte que entra depois muda a resposta: a carga entra na chave do cache
    assert _carga() != _carga(("f_despesas", ONTEM))
    assert hash(_carga(("f_despesas", ONTEM))) == hash(_carga(("f_despesas", ONTEM)))


def test_catalogo_usa_as_mesmas_familias_das_telas() -> None:
    for painel in catalogo.PAINEIS:
        assert painel.usa == USA[painel.tela]
