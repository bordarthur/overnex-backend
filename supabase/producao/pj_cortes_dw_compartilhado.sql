-- PJ Cortes — fontes nas tabelas novas do DW, que juntam as empresas de todos os clientes
-- (produção).
--
-- HISTÓRICO: aplicado em 09/12/2026. Depois da migration 42 (11/12/2026), a parte 2 falha (as
-- três tabelas do sistema antigo não existem mais): não rode de novo.
--
-- NÃO é migration: rode no SQL Editor do Supabase DEPOIS da migration 41 (`supabase db push`)
-- e com a carga nova publicada (sem ela, a carga lê o arquivo inteiro para a PJ e falha nas
-- empresas dos outros clientes). Pode rodar mais de uma vez.
--
-- Base: inventário do bucket de 09/12/2026.
-- 1. 15 fontes passam aos arquivos novos (dbo_f_vendas, dbo_d_cliente…), com
--    arquivo_compartilhado e coluna_empresa. Os valores de EMPRESA da PJ nesses arquivos
--    ('1 PJ Cortes', '2 PJ Cortes', ' PJ Cortes', 'PJ Cortes', 'PJ CORTES') já estão no
--    cfg.mapa_empresa (pj_cortes_cadastro.sql). As colunas que mudaram de nome ou saíram vão
--    no de_para_colunas (coluna do mart → coluna do arquivo; null = fica vazia): as tabelas do
--    mart e a API não mudam.
-- 2. f_vendas_agile_pj_cortes, f_devolucao_pj_agile e f_lancamentos_pj_cortes saíram do
--    snapshot. As vendas do sistema antigo vêm agora em dbo_f_vendas (382.102 linhas da PJ =
--    201.461 + 180.641): as fontes são desligadas e os dados delas apagados do mart, com o
--    resumo mensal. A API soma toda tabela f_vendas_* do cliente, ativa ou não: sem apagar, a
--    venda do sistema antigo contaria duas vezes.
--
-- Muda para quem usa: f_fluxo_pj e f_lancamentos_agrupados_pj passam a ter unidade (antes,
-- dado do cliente inteiro). A linha sem Empresa dos agrupados e as linhas sem EMPRESA de
-- dbo_f_vendas ficam de fora. Sem CodConta no fluxo, o rodapé "Sem classificação" do Fluxo
-- de caixa diz "sem conta no ERP" no lugar de "conta X do ERP".
--
-- Continuam como estão (tabelas só da PJ): d_banco_pj, d_custo_pj, f_pagas_pj,
-- f_recebidas_pj, f_meta_compras_pj_cortes, f_orcamento_comercial_pj_cortes e
-- f_orcamento_ticket_pj_cortes.

begin;

-- 1. fontes nos arquivos novos
update cfg.fonte_carga f
   set caminho_bucket        = 'dataflow/dbo_' || v.arquivo || '/dbo_' || v.arquivo || '.parquet',
       coluna_empresa        = v.coluna_empresa,
       arquivo_compartilhado = true,
       de_para_colunas       = v.de_para::jsonb,
       ativo                 = true
  from cfg.cliente c,
       (values
        -- tabela do mart               arquivo                    coluna_empresa  de_para
        ('d_bitem_pj',                  'd_bitem',                 'EMPRESA',
            '{"id_secao": null, "id_secao_cmv": null}'),
        ('d_cliente_pj',                'd_cliente',               'EMPRESA',
            '{"ven_codigo": "en_vendedor"}'),
        ('d_fornecedor_pj',             'd_fornecedor',            'EMPRESA',  '{}'),
        ('d_vendedor_pj',               'd_vendedor',              'EMPRESA',  '{}'),
        ('f_compras_pj',                'f_compras',               'EMPRESA',  '{}'),
        ('f_despesas_pj',               'f_despesas',              'EMPRESA',
            '{"en_numdoc": "en_numdocumento", "en_datemi": "en_dataemissao",'
            ' "en_datven": "en_datavencimento", "en_datpag": "en_datapagamento"}'),
        ('f_devolucao_pj',              'f_devolucao',             'EMPRESA',  '{}'),
        ('f_estoque_pj',                'f_estoque',               'EMPRESA',  '{}'),
        ('f_fluxo_pj',                  'f_fluxo',                 'Empresas',
            '{"Empresas": "Empresa", "Transacao": null, "Banco": null, "ValorEntrada": null,'
            ' "ValorSaida": null, "CodContaCred": null, "CodContaDeb": null,'
            ' "Descricao2": null, "Tipo": null, "Rotina": null, "Moeda": null,'
            ' "Estorno": null, "Origem": null, "CodConta": null,'
            ' "ColunaVerificacao": null, "Id_LANN": null}'),
        ('f_folha_pj_cortes',           'f_folha',                 'EMPRESA',  '{}'),
        ('f_lancamentos_agrupados_pj',  'f_lancamentos_agrupados', 'Empresa',
            '{"Id_Descritivo": "ID Descritivo"}'),
        ('f_metas_comercial_pj',        'f_metas_comercial',       'EMPRESA',  '{}'),
        ('f_orcamento_pj',              'f_orcamento',             'EMPRESA',  '{}'),
        ('f_receitas_pj',               'f_receitas',              'EMPRESA',
            '{"en_numdoc": "en_numdocumento", "codigoplanocliente": "en_codigoplanocliente"}'),
        ('f_vendas_pj',                 'f_vendas',                'EMPRESA',  '{}')
       ) v (tabela, arquivo, coluna_empresa, de_para)
 where c.slug = 'pj-cortes'
   and f.cliente_id = c.id
   and f.tipo = 'tabela'
   and f.tabela_destino = v.tabela;

-- 2. tabelas que saíram do snapshot: fonte desligada e dados apagados
update cfg.fonte_carga f
   set ativo = false
  from cfg.cliente c
 where c.slug = 'pj-cortes'
   and f.cliente_id = c.id
   and f.tabela_destino in
       ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile', 'f_lancamentos_pj_cortes');

delete from mart.f_vendas_agile_pj_cortes
 where _cliente_id = (select id from cfg.cliente where slug = 'pj-cortes');
delete from mart.f_devolucao_pj_agile
 where _cliente_id = (select id from cfg.cliente where slug = 'pj-cortes');
delete from mart.f_lancamentos_pj_cortes
 where _cliente_id = (select id from cfg.cliente where slug = 'pj-cortes');
delete from mart.resumo_mensal
 where cliente_id = (select id from cfg.cliente where slug = 'pj-cortes')
   and tabela in ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile', 'f_lancamentos_pj_cortes');

-- conferência
do $$
declare
    cliente uuid := (select id from cfg.cliente where slug = 'pj-cortes');
begin
    if (select count(*) from cfg.fonte_carga
         where cliente_id = cliente and ativo and arquivo_compartilhado) <> 15 then
        raise exception 'esperava 15 fontes da PJ Cortes nos arquivos compartilhados';
    end if;
    if exists (select 1 from cfg.fonte_carga
                where cliente_id = cliente and ativo
                  and tabela_destino in ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile',
                                         'f_lancamentos_pj_cortes')) then
        raise exception 'alguma fonte que saiu do snapshot continua ativa';
    end if;
end $$;

select f.tabela_destino, f.caminho_bucket, f.coluna_empresa, f.arquivo_compartilhado,
       f.de_para_colunas, f.ativo
  from cfg.fonte_carga f
  join cfg.cliente c on c.id = f.cliente_id and c.slug = 'pj-cortes'
 order by f.ativo desc, f.tabela_destino;

commit;
