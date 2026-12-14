-- Migration 43 — as tabelas do DW compartilhado perdem o sufixo do cliente: mart.d_bitem_pj
-- vira mart.d_bitem, mart.f_vendas_pj vira mart.f_vendas etc.
--
-- Por quê: os nomes vieram do DW antigo, que tinha uma tabela por cliente (dbo.d_BItem_PJ).
-- Desde 09/12/2026, o DW junta todas as empresas numa tabela só (migration 41), e as do mart
-- já guardam a PJ Cortes e a Distribuidora Overnex (o RLS separa os clientes por
-- _cliente_id). Os próximos clientes (Rap10, Fricol…) entram nelas também: o "_pj" no nome
-- enganaria. O nome novo é o do arquivo do DW (dbo_d_bitem → d_bitem).
--
-- Renomeia as 15 tabelas que leem os arquivos compartilhados e troca o nome guardado em
-- cfg.fonte_carga.tabela_destino (de todos os clientes), cfg.perfil_tabela e
-- mart.resumo_mensal. Os arquivos da demo no bucket passam a ter o nome da tabela
-- (demo/distribuidora-overnex/d_bitem.parquet), como o gerador novo grava.
-- Continuam com o sufixo as tabelas que vêm de arquivos só da PJ: d_banco_pj, d_custo_pj,
-- f_pagas_pj, f_recebidas_pj, f_meta_compras_pj_cortes, f_orcamento_comercial_pj_cortes e
-- f_orcamento_ticket_pj_cortes. Índices, chaves e políticas mantêm os nomes antigos (o
-- rename não os troca, e nada os cita pelo nome).
--
-- ORDEM: publique antes a API, a carga e o gerador da demo novos (release). Eles acham as
-- tabelas pela família do prefixo (f_vendas_ pega f_vendas e f_vendas_pj) e funcionam com os
-- dois nomes; a API de antes só acha f_vendas_* e perderia as tabelas renomeadas. Depois desta
-- migration, rode o diario.yml à mão: até lá, a demo lê os arquivos com o nome antigo.

alter table mart.d_bitem_pj rename to d_bitem;
alter table mart.d_cliente_pj rename to d_cliente;
alter table mart.d_fornecedor_pj rename to d_fornecedor;
alter table mart.d_vendedor_pj rename to d_vendedor;
alter table mart.f_compras_pj rename to f_compras;
alter table mart.f_despesas_pj rename to f_despesas;
alter table mart.f_devolucao_pj rename to f_devolucao;
alter table mart.f_estoque_pj rename to f_estoque;
alter table mart.f_fluxo_pj rename to f_fluxo;
alter table mart.f_folha_pj_cortes rename to f_folha;
alter table mart.f_lancamentos_agrupados_pj rename to f_lancamentos_agrupados;
alter table mart.f_metas_comercial_pj rename to f_metas_comercial;
alter table mart.f_orcamento_pj rename to f_orcamento;
alter table mart.f_receitas_pj rename to f_receitas;
alter table mart.f_vendas_pj rename to f_vendas;

-- de-para dos nomes, para os cadastros que guardam o nome da tabela
create temp table renomear (antigo text primary key, novo text not null unique);
insert into renomear (antigo, novo) values
    ('d_bitem_pj',                 'd_bitem'),
    ('d_cliente_pj',               'd_cliente'),
    ('d_fornecedor_pj',            'd_fornecedor'),
    ('d_vendedor_pj',              'd_vendedor'),
    ('f_compras_pj',               'f_compras'),
    ('f_despesas_pj',              'f_despesas'),
    ('f_devolucao_pj',             'f_devolucao'),
    ('f_estoque_pj',               'f_estoque'),
    ('f_fluxo_pj',                 'f_fluxo'),
    ('f_folha_pj_cortes',          'f_folha'),
    ('f_lancamentos_agrupados_pj', 'f_lancamentos_agrupados'),
    ('f_metas_comercial_pj',       'f_metas_comercial'),
    ('f_orcamento_pj',             'f_orcamento'),
    ('f_receitas_pj',              'f_receitas'),
    ('f_vendas_pj',                'f_vendas');

-- arquivos da demo: o nome do arquivo acompanha o da tabela
update cfg.fonte_carga f
   set caminho_bucket = 'demo/distribuidora-overnex/' || r.novo || '.parquet'
  from renomear r
 where f.tabela_destino = r.antigo
   and f.caminho_bucket = 'demo/distribuidora-overnex/' || r.antigo || '.parquet';

update cfg.fonte_carga f
   set tabela_destino = r.novo
  from renomear r
 where f.tabela_destino = r.antigo;

update cfg.perfil_tabela p
   set tabela = r.novo
  from renomear r
 where p.tabela = r.antigo;

update mart.resumo_mensal m
   set tabela = r.novo
  from renomear r
 where m.tabela = r.antigo;

-- conferência: nenhum nome antigo sobrou
do $$
begin
    if exists (select 1 from pg_tables t join renomear r on r.antigo = t.tablename
                where t.schemaname = 'mart')
       or exists (select 1 from cfg.fonte_carga f join renomear r on r.antigo = f.tabela_destino)
       or exists (select 1 from cfg.perfil_tabela p join renomear r on r.antigo = p.tabela)
       or exists (select 1 from mart.resumo_mensal m join renomear r on r.antigo = m.tabela) then
        raise exception 'sobrou nome antigo de tabela depois do rename';
    end if;
end
$$;

drop table renomear;
