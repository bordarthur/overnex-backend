"""Partes comuns à sessão e às telas no formato do front (camelCase): cliente, última
carga e meses com dados."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.core.tabelas import da_familia
from app.telas.calendario import ultimo_dia_do_mes

# meses no filtro "Período"
MESES_NA_LISTA = 24

MESES = (
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
)


class ModeloCamel(BaseModel):
    """Campos em snake_case no Python e camelCase no JSON, como no contrato do front.

    As rotas usam `response_model_exclude_defaults=True`: campo opcional (com padrão)
    sem valor sai do JSON, como o `campo?:` do TypeScript; campo obrigatório que aceita
    None sai como null.
    """

    model_config = ConfigDict(
        extra="forbid", frozen=True, alias_generator=to_camel, populate_by_name=True
    )


class Cliente(ModeloCamel):
    nome: str
    sigla: str
    # só caminho do próprio domínio: a CSP do front recusa imagem de fora
    logo_url: str | None


@dataclass(frozen=True)
class FonteAtrasada:
    """Fonte ativa do cliente cuja última carga ok é de antes do corte mais recente."""

    tabela: str
    data: date


@dataclass(frozen=True)
class UltimaCarga:
    # o corte mais recente entre as fontes do cliente: o "hoje" dos cálculos das telas
    data_snapshot: date
    fim: datetime | None
    # as fontes que ficaram para trás desse corte (carga parcial, fonte com erro ou carga
    # ainda rodando): a tela que lê uma delas avisa (aviso_de_atraso). Entra na chave do
    # cache: a fonte que entra depois muda a resposta (auditoria de 16/12/2026, OV-03)
    atrasadas: tuple[FonteAtrasada, ...] = ()


def sigla(nome: str) -> str:
    """Iniciais da primeira e da última palavra: "Cliente Demo" → "CD"."""
    palavras = nome.split()
    if not palavras:
        return ""
    if len(palavras) == 1:
        return palavras[0][:2].upper()
    return (palavras[0][0] + palavras[-1][0]).upper()


def rotulo_mes(mes: date) -> str:
    """Rótulo do mês, ex.: Outubro de 2026."""
    return f"{MESES[mes.month - 1]} de {mes.year}"


def rotulo_mes_curto(mes: date) -> str:
    """Nome curto do mês, com a inicial maiúscula (a célula do calendário do filtro
    "Período"), ex.: Dez."""
    return MESES[mes.month - 1][:3]


SQL_CLIENTE = "select nome, logo_url from cfg.cliente where id = %s"


def cliente_da_linha(linha: Mapping[str, Any] | None) -> Cliente:
    if linha is None:  # o vínculo já garantiu o cliente; RLS não deixaria faltar
        raise LookupError("cliente do vínculo não encontrado")
    logo: str | None = linha["logo_url"]
    return Cliente(
        nome=linha["nome"],
        sigla=sigla(linha["nome"]),
        logo_url=logo if logo and logo.startswith("/") and not logo.startswith("//") else None,
    )


# A última fonte ok do cliente dá o corte; `atrasadas`, as fontes ativas (do tipo tabela, com
# alguma carga ok) cuja última carga ok tem data anterior a ele. Uma linha só, na mesma ida.
SQL_ULTIMA_CARGA = """
    with ultima as (
        select cf.cliente_id, cf.data_snapshot, cf.fim
          from mart.carga_fonte cf
         where cf.cliente_id = %s
           and cf.status = 'ok'
         order by cf.inicio desc, cf.id desc
         limit 1
    )
    select u.data_snapshot, u.fim,
           coalesce((
               select json_agg(json_build_object('tabela', f.tabela_destino,
                                                 'data', ok.data_snapshot)
                               order by f.tabela_destino)
                 from cfg.fonte_carga f
                cross join lateral (
                      select cf.data_snapshot
                        from mart.carga_fonte cf
                       where cf.fonte_id = f.id and cf.status = 'ok'
                       order by cf.inicio desc, cf.id desc
                       limit 1
                     ) ok
                where f.cliente_id = u.cliente_id
                  and f.ativo
                  and f.tipo = 'tabela'
                  and ok.data_snapshot < u.data_snapshot
           ), '[]'::json) as atrasadas
      from ultima u
"""


def carga_da_linha(linha: Mapping[str, Any] | None) -> UltimaCarga | None:
    if linha is None:
        return None
    atrasadas = tuple(
        FonteAtrasada(
            tabela=a["tabela"],
            data=a["data"] if isinstance(a["data"], date) else date.fromisoformat(a["data"]),
        )
        for a in linha.get("atrasadas") or ()
    )
    return UltimaCarga(data_snapshot=linha["data_snapshot"], fim=linha["fim"], atrasadas=atrasadas)


# o que cada família de tabela é, para o aviso da tela (app.core.tabelas.da_familia)
NOME_DA_FONTE: tuple[tuple[str, str], ...] = (
    # o mais específico antes: f_lancamentos_agrupados_ também é da família f_lancamentos_
    ("f_lancamentos_agrupados_", "lançamentos da DRE"),
    ("f_lancamentos_", "lançamentos"),
    ("f_vendas_", "vendas"),
    ("f_metas_", "metas"),
    ("f_receitas_", "contas a receber"),
    ("f_despesas_", "contas a pagar"),
    ("f_orcamento_", "orçamento"),
    ("f_devolucao_", "devoluções"),
    ("f_fluxo_", "fluxo de caixa"),
    ("f_folha_", "folha"),
    ("f_estoque_", "estoque"),
    ("f_compras_", "compras"),
    ("f_entregas_", "entregas"),
    ("d_bitem_", "cadastro de produtos"),
    ("d_cliente_", "cadastro de clientes"),
    ("d_fornecedor_", "cadastro de fornecedores"),
    ("d_vendedor_", "cadastro de vendedores"),
    ("d_rotas_", "cadastro de rotas"),
    ("d_veiculos_", "cadastro de veículos"),
    ("d_motorista_", "cadastro de motoristas"),
)


def nome_da_fonte(tabela: str) -> str:
    return next((nome for p, nome in NOME_DA_FONTE if da_familia(tabela, p)), tabela)


def aviso_de_atraso(carga: UltimaCarga | None, usa: Iterable[str]) -> str | None:
    """O aviso da tela que lê uma fonte atrasada (das famílias `usa`), pronto para o front:
    "Contas a pagar até 15/12/2026; o resto até 16/12/2026. A próxima carga completa
    atualiza." None se nenhuma fonte que a tela lê ficou para trás (auditoria de 16/12/2026,
    OV-03: a data do topo não diz mais que tudo está em dia)."""
    if carga is None:
        return None
    prefixos = tuple(usa)
    por_data: dict[date, list[str]] = {}
    for a in carga.atrasadas:
        if da_familia(a.tabela, prefixos):
            nome = nome_da_fonte(a.tabela)
            nomes = por_data.setdefault(a.data, [])
            if nome not in nomes:
                nomes.append(nome)
    if not por_data:
        return None
    partes = [f"{_juntar(nomes)} até {d:%d/%m/%Y}" for d, nomes in sorted(por_data.items())]
    texto = "; ".join(partes)
    return (
        f"{texto[0].upper()}{texto[1:]}; o resto até {carga.data_snapshot:%d/%m/%Y}. "
        "A próxima carga completa atualiza."
    )


def _juntar(nomes: list[str]) -> str:
    return nomes[0] if len(nomes) == 1 else f"{', '.join(nomes[:-1])} e {nomes[-1]}"


@dataclass(frozen=True)
class MesComDados:
    # primeiro dia do mês
    mes: date
    # no mês do snapshot, a data do snapshot; nos outros, o último dia do mês
    dados_ate: date


def meses_disponiveis(meses: Iterable[date], data_snapshot: date | None) -> list[MesComDados]:
    """Os `meses` e o mês do snapshot, do mais recente para o mais antigo, até
    MESES_NA_LISTA; nenhum depois do mês do snapshot."""
    todos = {m.replace(day=1) for m in meses}
    snapshot = data_snapshot.replace(day=1) if data_snapshot else None
    if snapshot is not None:
        todos = {m for m in todos if m <= snapshot} | {snapshot}
    return [
        MesComDados(
            mes=m,
            dados_ate=data_snapshot if data_snapshot and m == snapshot else ultimo_dia_do_mes(m),
        )
        for m in sorted(todos, reverse=True)[:MESES_NA_LISTA]
    ]


SQL_MESES = """
    select distinct mes
      from mart.resumo_mensal
     where cliente_id = %s and medida = 'faturado'
       and (tabela = 'f_vendas' or starts_with(tabela, 'f_vendas_'))
"""
