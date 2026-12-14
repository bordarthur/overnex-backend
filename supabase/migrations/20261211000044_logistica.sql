-- Migration 44 — tabelas da logística: entregas, rotas, veículos e motoristas (painel LOG-01).
--
-- Por quê: em 11/12/2026, o DW passou a ter dbo.f_Entregas, dbo.d_Rotas, dbo.d_Veiculos e
-- dbo.d_Motorista (ainda vazias), com os nomes que o catálogo do painel Logística espera
-- (app/admin/catalogo.py: f_entregas_, d_rotas_, d_veiculos_, d_motorista_). Mesmo padrão das
-- tabelas do DW compartilhado (migrations 41 e 43): sem sufixo de cliente, o RLS separa os
-- clientes por _cliente_id. A Distribuidora Overnex (demo) já grava nelas
-- (jobs/demo/demo/logistica.py); as fontes da PJ entram quando o DW tiver dado.
--
-- Colunas e tipos do inventário do bucket de 11/12/2026, com duas diferenças:
-- - os códigos (carga, pedido, veículo, motorista, cliente, vendedor) são texto, como em
--   d_cliente e d_vendedor: o DW manda inteiro, e a carga o grava como texto (COPY em CSV),
--   para o cruzamento com as outras tabelas não depender de conversão;
-- - EMPRESA nas três dimensões: o DW ainda não a tem, e sem ela o arquivo que junta todos os
--   clientes não separa o motorista 15 da PJ do de outro cliente (pedido ao DW). Enquanto
--   faltar, a fonte da PJ usa {"EMPRESA": null} no de_para_colunas e não é compartilhada.
-- Valores sem a precisão do DW (numeric, não numeric(18, 3)), como nas outras tabelas.
--
-- Só adição: a API e a carga publicadas não dependem dela. O painel continua sem dado real
-- até a regra do LOG-01 ler estas tabelas (app/telas/paineis/logistica.py).

-- dataflow/dbo_f_entregas/dbo_f_entregas.parquet: um pedido entregue por linha, com a carga
-- (a viagem) em que saiu
create table mart.f_entregas (
    _linha      bigint not null,
    _cliente_id uuid   not null references cfg.cliente (id),
    _empresa_id uuid,
    "en_numcarga"        text,
    "en_numpedido"       text,
    "en_datapedido"      date,
    "en_datasaida"       date,
    "en_datachegada"     date,
    "en_capacidade"      numeric,
    "en_codigoveiculo"   text,
    "en_codigomotorista" text,
    "en_nomerota"        text,
    "en_codigocliente"   text,
    "en_codigovendedor"  text,
    "en_valorcarga"      numeric,
    "en_pesocarga"       numeric,
    "en_valorpedido"     numeric,
    "en_pesopedido"      numeric,
    "EMPRESA"            text,
    "_data_snapshot"     date,
    primary key (_cliente_id, _linha),
    foreign key (_empresa_id, _cliente_id) references cfg.empresa (id, cliente_id)
);
select mart.preparar_tabela_dados('f_entregas');

-- dataflow/dbo_d_rotas/dbo_d_rotas.parquet
create table mart.d_rotas (
    _linha      bigint not null,
    _cliente_id uuid   not null references cfg.cliente (id),
    _empresa_id uuid,
    "en_nomerota"    text,
    "en_cidades"     text,
    "EMPRESA"        text,
    "_data_snapshot" date,
    primary key (_cliente_id, _linha),
    foreign key (_empresa_id, _cliente_id) references cfg.empresa (id, cliente_id)
);
select mart.preparar_tabela_dados('d_rotas');

-- dataflow/dbo_d_veiculos/dbo_d_veiculos.parquet
create table mart.d_veiculos (
    _linha      bigint not null,
    _cliente_id uuid   not null references cfg.cliente (id),
    _empresa_id uuid,
    "en_codigoveiculo" text,
    "en_tipo"          text,
    "en_placa"         text,
    "EMPRESA"          text,
    "_data_snapshot"   date,
    primary key (_cliente_id, _linha),
    foreign key (_empresa_id, _cliente_id) references cfg.empresa (id, cliente_id)
);
select mart.preparar_tabela_dados('d_veiculos');

-- dataflow/dbo_d_motorista/dbo_d_motorista.parquet (nome de pessoa: fonte com dado nominal)
create table mart.d_motorista (
    _linha      bigint not null,
    _cliente_id uuid   not null references cfg.cliente (id),
    _empresa_id uuid,
    "en_codigomotorista" text,
    "en_nome"            text,
    "EMPRESA"            text,
    "_data_snapshot"     date,
    primary key (_cliente_id, _linha),
    foreign key (_empresa_id, _cliente_id) references cfg.empresa (id, cliente_id)
);
select mart.preparar_tabela_dados('d_motorista');
