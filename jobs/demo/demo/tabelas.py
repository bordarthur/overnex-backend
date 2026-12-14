"""As tabelas do mart que a demonstração preenche, com as colunas de cada uma.

São as tabelas do DW compartilhado (migrations 12, 13, 18, 23 e 42; sem o sufixo da PJ desde
a 43), que a PJ Cortes também usa: a carga troca só as linhas do cliente da demonstração, e
o RLS separa os dois. O nome de cada uma é também o do arquivo no bucket. As colunas e os
tipos precisam ser os do mart (o teste tests/test_esquema.py confere contra as migrations):
texto → string, numeric → double, date → date32. Todo arquivo leva _data_snapshot, como os
do snapshot.
"""

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any, Literal

import pyarrow as pa

Tipo = Literal["text", "numeric", "date"]

ESQUEMAS: Mapping[str, tuple[tuple[str, Tipo], ...]] = {
    "d_bitem": (
        ("en_codigoproduto", "text"),
        ("en_nome", "text"),
        ("en_grupo", "text"),
        ("en_secao", "text"),
        ("en_valorunitario", "numeric"),
        ("en_custounitario", "numeric"),
        ("EMPRESA", "text"),
        ("id_secao", "text"),
        ("id_secao_cmv", "text"),
        # do DW de 11/12/2026 (migration 42): o gerador não preenche
        ("en_UND", "text"),
        ("en_peso", "numeric"),
    ),
    "d_cliente": (
        ("en_codigocliente", "text"),
        ("en_razaosocial", "text"),
        ("en_fantasia", "text"),
        ("en_endereco", "text"),
        ("en_bairro", "text"),
        ("en_cidade", "text"),
        ("en_UF", "text"),
        ("en_cep", "text"),
        ("en_ramo", "text"),
        ("en_limitecredito", "numeric"),
        ("ven_codigo", "text"),
        ("Grupo", "text"),
        ("en_canal", "text"),
        ("EMPRESA", "text"),
    ),
    "f_compras": (
        ("en_numrecebimento", "text"),
        ("en_numpedido", "text"),
        ("en_codigoplanocliente", "text"),
        ("en_codigofornecedor", "text"),
        ("en_dataemissao", "date"),
        ("en_datavencimento", "date"),
        ("en_datapagamento", "date"),
        ("en_observacao", "text"),
        ("nf_codigoproduto", "text"),
        ("nf_quantidade", "numeric"),
        ("nf_custounitario", "numeric"),
        ("EMPRESA", "text"),
        # do DW de 11/12/2026 (migration 42): o gerador não preenche
        ("en_datarecebimento", "date"),
        ("en_situacaopedido", "text"),
    ),
    "d_fornecedor": (
        ("en_codigofornecedor", "text"),
        ("en_razaosocial", "text"),
        ("en_fantasia", "text"),
        ("en_endereco", "text"),
        ("en_cidade", "text"),
        ("en_uf", "text"),
        ("en_canal", "text"),
        ("EMPRESA", "text"),
    ),
    "d_vendedor": (
        ("en_codigovendedor", "text"),
        ("en_nome", "text"),
        ("en_cpf", "text"),
        ("en_dtentrada", "text"),
        ("en_dtsaida", "text"),
        ("Canal", "text"),
        ("sp_supervisor", "text"),
        ("EMPRESA", "text"),
    ),
    "f_estoque": (
        ("en_filial", "text"),
        ("en_codigoproduto", "text"),
        ("en_saldoestoque", "numeric"),
        ("EMPRESA", "text"),
    ),
    "f_despesas": (
        ("en_numdoc", "text"),
        ("en_numlancamento", "text"),
        ("en_datemi", "date"),
        ("en_datven", "date"),
        ("en_datpag", "date"),
        ("en_codigoplanocliente", "text"),
        ("en_nomeplanocliente", "text"),
        ("en_observacao", "text"),
        ("en_codigofornecedor", "text"),
        ("en_valor", "numeric"),
        ("en_valorpago", "numeric"),
        ("en_valorjuro", "numeric"),
        ("EMPRESA", "text"),
    ),
    "f_folha": (
        ("NOME", "text"),
        ("CARGO", "text"),
        ("SETOR", "text"),
        ("EMPRESA", "text"),
        ("REGIME", "text"),
        ("CONTRATO", "text"),
        ("Id_Funcao", "text"),
        ("Data", "date"),
        ("Lancamento", "text"),
        ("Valor", "numeric"),
        ("Descritivo", "text"),
        ("Id_Descritivo", "text"),
    ),
    "f_fluxo": (
        ("Empresas", "text"),
        ("Transacao", "text"),
        ("Banco", "text"),
        ("Data", "date"),
        ("ValorEntrada", "numeric"),
        ("ValorSaida", "numeric"),
        ("Valor", "numeric"),
        ("CodContaCred", "text"),
        ("CodContaDeb", "text"),
        ("Descricao", "text"),
        ("Descricao2", "text"),
        ("Tipo", "text"),
        ("Rotina", "text"),
        ("Moeda", "text"),
        ("Estorno", "text"),
        ("Origem", "text"),
        ("CodConta", "text"),
        ("ColunaVerificacao", "text"),
        ("Id_LANN", "text"),
        ("Id_Descritivo", "text"),
        # do DW de 11/12/2026 (migration 42): o gerador não preenche
        ("Descritivo", "text"),
    ),
    "f_lancamentos_agrupados": (
        ("Empresa", "text"),
        ("Data", "date"),
        ("Id_Descritivo", "text"),
        ("Valor", "numeric"),
    ),
    "f_metas_comercial": (
        ("Data", "date"),
        ("Volume", "numeric"),
        ("Valor", "numeric"),
        ("Mix", "numeric"),
        ("NDeClientes", "numeric"),
        ("en_vendedor", "text"),
        ("EMPRESA", "text"),
    ),
    "f_orcamento": (
        ("Data", "date"),
        ("Valor", "numeric"),
        ("Id_Descritivo", "text"),
        ("Cenario", "text"),
        ("EMPRESA", "text"),
    ),
    "f_receitas": (
        ("en_numdoc", "text"),
        ("en_dataemissao", "date"),
        ("en_datavencimento", "date"),
        ("en_datapagamento", "date"),
        ("codigoplanocliente", "text"),
        ("en_observacao", "text"),
        ("en_codigovendedor", "text"),
        ("en_codigocliente", "text"),
        ("en_valor", "numeric"),
        ("en_valorpago", "numeric"),
        ("en_valorjuro", "numeric"),
        ("EMPRESA", "text"),
    ),
    "f_vendas": (
        ("en_dataemissao", "date"),
        ("en_numpedido", "text"),
        ("en_codigoproduto", "text"),
        ("en_codigocliente", "text"),
        ("en_quantidade", "numeric"),
        ("en_valortotal", "numeric"),
        ("en_custototal", "numeric"),
        ("en_codigovendedor", "text"),
        ("it_grupo", "text"),
        ("EMPRESA", "text"),
    ),
    # logística (migration 44)
    "f_entregas": (
        ("en_numcarga", "text"),
        ("en_numpedido", "text"),
        ("en_datapedido", "date"),
        ("en_datasaida", "date"),
        ("en_datachegada", "date"),
        ("en_capacidade", "numeric"),
        ("en_codigoveiculo", "text"),
        ("en_codigomotorista", "text"),
        ("en_nomerota", "text"),
        ("en_codigocliente", "text"),
        ("en_codigovendedor", "text"),
        ("en_valorcarga", "numeric"),
        ("en_pesocarga", "numeric"),
        ("en_valorpedido", "numeric"),
        ("en_pesopedido", "numeric"),
        ("EMPRESA", "text"),
    ),
    "d_rotas": (
        ("en_nomerota", "text"),
        ("en_cidades", "text"),
        ("EMPRESA", "text"),
    ),
    "d_veiculos": (
        ("en_codigoveiculo", "text"),
        ("en_tipo", "text"),
        ("en_placa", "text"),
        ("EMPRESA", "text"),
    ),
    "d_motorista": (
        ("en_codigomotorista", "text"),
        ("en_nome", "text"),
        ("EMPRESA", "text"),
    ),
}

TIPOS_ARROW: Mapping[Tipo, pa.DataType] = {
    "text": pa.string(),
    "numeric": pa.float64(),
    "date": pa.date32(),
}


def esquema(tabela: str) -> pa.Schema:
    return pa.schema(
        [pa.field(nome, TIPOS_ARROW[tipo]) for nome, tipo in ESQUEMAS[tabela]]
        + [pa.field("_data_snapshot", pa.date32())]
    )


def montar(tabela: str, linhas: Iterable[Mapping[str, Any]], data_snapshot: date) -> pa.Table:
    """As linhas (dicionários coluna → valor; coluna ausente = vazio) no formato do arquivo."""
    colunas = [nome for nome, _ in ESQUEMAS[tabela]]
    registros = [
        {**{c: linha.get(c) for c in colunas}, "_data_snapshot": data_snapshot} for linha in linhas
    ]
    return pa.Table.from_pylist(registros, schema=esquema(tabela))
