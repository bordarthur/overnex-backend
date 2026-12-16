"""Seção Compras da Visão geral (módulo Distribuidora): o resumo do painel Compras, sem banco."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from app.core.db import Sessao
from app.seguranca.acesso import ContextoConsolidado
from app.seguranca.auth import UsuarioToken
from app.telas.paineis import compras
from app.telas.paineis.compras import MesCompras
from app.telas.visao_geral import compras as vg_compras
from app.telas.visao_geral.contrato import BlocoComprasMes, BlocoSugestao, CartaoVgxPar
from app.telas.visao_geral.vendas import mes_menos
from tests.test_paineis_compras import REF, _caixa, _produto, dados_ficticios

D = Decimal
DISTRIBUIDORA = UUID(int=4)
INDUSTRIA = UUID(int=5)


def _blocos(s: Any) -> tuple[BlocoComprasMes | None, BlocoSugestao | None]:
    par = s.cartoes[0]
    assert isinstance(par, CartaoVgxPar)
    mes = next((b for b in par.blocos if isinstance(b, BlocoComprasMes)), None)
    sug = next((b for b in par.blocos if isinstance(b, BlocoSugestao)), None)
    return mes, sug


def test_secao_com_o_mes_em_aberto() -> None:
    d = dados_ficticios()
    d.caixa = _caixa(2_000_000)
    s = vg_compras.montar_secao(d, None)
    assert s is not None
    assert (s.id, s.modulo, s.escopo) == ("compras", "Distribuidora", None)
    rotulos = [k.rotulo for k in s.kpis]
    assert rotulos == [
        "Comprado até 12/10",
        "Sugestão de compra",
        "Prazo de pagamento",
        "Em trânsito",
    ]
    assert all(k.explicacao and k.tela_destino == "compras" for k in s.kpis)
    comprado, sugestao, prazo, _ = s.kpis
    # mediana dos 12 meses fechados: 2.465.000; 2.530.000 é 2,6% acima (atenção)
    assert comprado.curto == "mediana R$ 2,47 mi"
    assert (comprado.delta, comprado.delta_ruim, comprado.status) == ("+3%", True, "atencao")
    assert sugestao.curto is not None
    assert sugestao.curto.endswith(", 15 dias")
    # caixa folgado: saudável
    assert sugestao.status == "saudavel"
    # paga em 24 dias e recebe em 31: paga antes de receber
    assert (prazo.curto, prazo.delta, prazo.delta_ruim, prazo.status) == (
        "recebe em 31 dias",
        "−7 dias",
        True,
        "atencao",
    )
    assert s.resumo.startswith("Já comprou 3% acima da mediana de um mês inteiro")

    mes, sug = _blocos(s)
    assert mes is not None
    assert sug is not None
    # os 5 fechados mais recentes e outubro
    assert mes.rotulos == ["mai-26", "jun-26", "jul-26", "ago-26", "set-26", "out-26"]
    assert set(mes.orcado) == {2_465_000}
    assert mes.parcial is True
    assert mes.rotulo_parcial == "até 12/10"
    # 2.530.000 + 2.465.000 × 19 ÷ 31
    assert mes.projetado == 4_040_806
    assert mes.acima[-1] is True
    assert mes.legenda.orcado == "Mediana"
    # o zerado primeiro? nenhum zerado: o de menos dias de venda
    assert sug.linhas[0].produto == "Produto contrafile"
    assert sug.linhas[0].quantidade == "5.451 kg"
    assert sug.dias_ideal == 15
    # mínimos diferentes (15 e 12 dias ideais, o mínimo do BI): o de cada linha
    assert sug.dias_minimo is None
    assert {ln.dias_minimo for ln in sug.linhas} >= {D(15), D(12)}
    assert sug.resumo[1].texto == "itens a repor em 15 dias"
    assert sug.rotulo_link is not None
    assert sug.rotulo_link.startswith("Ver os ")


def test_minimo_comum_vai_no_bloco() -> None:
    d = dados_ficticios()
    d.produtos = [replace(p, dias_ideais=D(14)) for p in d.produtos]
    s = vg_compras.montar_secao(d, None)
    assert s is not None
    _, sug = _blocos(s)
    assert sug is not None
    assert sug.dias_minimo == 14
    assert all(ln.dias_minimo is None for ln in sug.linhas)


def test_zerado_primeiro_e_critico() -> None:
    d = dados_ficticios()
    d.produtos = [*d.produtos, _produto("zero", 0, secao="AVES", dias=12)]
    d.venda3 = {**d.venda3, "zero": D(1_000) * 92}
    s = vg_compras.montar_secao(d, None)
    assert s is not None
    _, sug = _blocos(s)
    assert sug is not None
    primeira = sug.linhas[0]
    assert (primeira.produto, primeira.motivo, primeira.status, primeira.rotulo_dias) == (
        "Produto zero",
        "Zerado",
        "critico",
        "zerado",
    )
    assert sug.resumo[0].status == "critico"
    assert sug.resumo[0].detalhe == "1 zerado"


def test_mes_fechado() -> None:
    d = dados_ficticios()
    d.ref = date(2026, 9, 30)
    s = vg_compras.montar_secao(d, None)
    assert s is not None
    assert s.kpis[0].rotulo == "Comprado em setembro"
    mes, _ = _blocos(s)
    assert mes is not None
    assert (mes.parcial, mes.projetado) == (False, None)


def test_sem_recebimento_sem_transito_e_sem_caixa_sem_status() -> None:
    d = dados_ficticios()
    d.transito = None
    d.caixa = None
    s = vg_compras.montar_secao(d, None)
    assert s is not None
    assert "Em trânsito" not in [k.rotulo for k in s.kpis]
    assert s.kpis[1].status is None


def test_sem_mediana_sem_secao() -> None:
    d = dados_ficticios()
    atual = REF.replace(day=1)
    d.meses = {atual: MesCompras(D(100), 1), mes_menos(atual, 1): MesCompras(D(100), 1)}
    assert vg_compras.montar_secao(d, None) is None


def _ctx(*setores: tuple[UUID, str | None]) -> ContextoConsolidado:
    sessao = Sessao(conn=object(), usuario=UsuarioToken(id_autenticacao=UUID(int=1)))  # type: ignore[arg-type]
    return ContextoConsolidado(
        sessao=sessao,
        usuario_id=UUID(int=2),
        cliente_id=UUID(int=3),
        unidades=None,
        empresas=tuple(e for e, _ in setores),
        papel="gestor",
        codigo_tela="VG-01",
        ve_dado_nominal=True,
        setor_das_empresas=setores,
    )


def test_sem_unidade_da_distribuidora_nao_le(monkeypatch: pytest.MonkeyPatch) -> None:
    def ler(*_: Any) -> None:
        raise AssertionError("não devia ler")

    monkeypatch.setattr(compras, "ler_dados", ler)
    assert vg_compras.secao_compras(_ctx((INDUSTRIA, "industria")), REF) is None


def test_sem_fonte_de_compras(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compras, "ler_dados", lambda *_: None)
    assert vg_compras.secao_compras(_ctx((DISTRIBUIDORA, "distribuidora")), REF) is None


def test_com_outra_unidade_conta_so_a_distribuidora(monkeypatch: pytest.MonkeyPatch) -> None:
    visto: dict[str, Any] = {}

    def ler(ctx: ContextoConsolidado, carga: Any) -> Any:
        visto["empresas"] = ctx.empresas
        visto["data"] = carga.data_snapshot
        return dados_ficticios()

    monkeypatch.setattr(compras, "ler_dados", ler)
    ctx = _ctx((DISTRIBUIDORA, "distribuidora"), (INDUSTRIA, "industria"))
    s = vg_compras.secao_compras(ctx, REF)
    assert s is not None
    assert s.secao.escopo == "Conta só a Distribuidora"
    assert visto == {"empresas": (DISTRIBUIDORA,), "data": REF}
