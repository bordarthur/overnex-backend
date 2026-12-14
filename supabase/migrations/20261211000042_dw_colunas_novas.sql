-- Migration 42 — colunas novas do DW no mart e as tabelas que saíram do DW apagadas.
--
-- Por quê: desde 11/12/2026, os arquivos compartilhados do DW (migration 41) trazem colunas
-- que o mart não tinha, e a carga as ignorava com aviso em mart.carga_fonte.mensagem. Tipos
-- tirados do inventário do bucket de 11/12/2026 (python -m carga.inspecionar):
--   - dbo_f_fluxo:   Descritivo (string)                                → mart.f_fluxo_pj
--   - dbo_f_compras: en_datarecebimento (date), en_situacaopedido (string) → mart.f_compras_pj
--   - dbo_d_bitem:   en_UND (string), en_peso (double)                  → mart.d_bitem_pj
-- Em 11/12/2026, só Descritivo vem preenchido; as outras quatro chegam vazias do DW. A carga
-- passa a gravá-las sozinha: ela lê toda coluna do mart que existe no arquivo.
--
-- As fontes que NÃO leem arquivo compartilhado (hoje, a Distribuidora Overnex, cujo gerador
-- não tem essas colunas) ganham as colunas novas como null no de_para_colunas: sem isso, a
-- carga falharia com "colunas faltando". Quando o arquivo da fonte passar a trazê-las, tire a
-- coluna do de_para_colunas dela.
--
-- f_vendas_agile_pj_cortes, f_devolucao_pj_agile e f_lancamentos_pj_cortes (migration 12)
-- saíram do snapshot em 09/12/2026: as vendas do sistema antigo vêm agora em dbo_f_vendas.
-- producao/pj_cortes_dw_compartilhado.sql desligou as fontes e esvaziou as tabelas. Nenhuma
-- tela as lê pelo nome; a API acha as tabelas pelas fontes do cliente
-- (visao_geral/vendas.tabelas_do_cliente), e sem a fonte elas somem dela. Esta migration
-- apaga, como a migration 24: o histórico de carga das fontes (mart.carga_fonte), os totais
-- (mart.resumo_mensal), as permissões de perfil (cfg.perfil_tabela), as fontes
-- (cfg.fonte_carga) e as tabelas. Não tem volta: para tê-las de novo, uma migration recria
-- as tabelas e a fonte volta ao cadastro.
--
-- Pode ir para produção a qualquer hora: a API e a carga publicadas não dependem dela.

-- 1. colunas novas
alter table mart.f_fluxo_pj
    add column "Descritivo" text;

alter table mart.f_compras_pj
    add column "en_datarecebimento" date,
    add column "en_situacaopedido"  text;

alter table mart.d_bitem_pj
    add column "en_UND"  text,
    add column "en_peso" numeric;

-- 2. fontes de arquivo de um cliente só: as colunas novas ficam vazias
update cfg.fonte_carga f
   set de_para_colunas = f.de_para_colunas || v.novas::jsonb
  from (values
        ('f_fluxo_pj',   '{"Descritivo": null}'),
        ('f_compras_pj', '{"en_datarecebimento": null, "en_situacaopedido": null}'),
        ('d_bitem_pj',   '{"en_UND": null, "en_peso": null}')
       ) v (tabela, novas)
 where f.tipo = 'tabela'
   and f.tabela_destino = v.tabela
   and not f.arquivo_compartilhado;

-- 3. tabelas que saíram do DW
delete from mart.carga_fonte cf
 using cfg.fonte_carga f
 where cf.fonte_id = f.id
   and f.tabela_destino in
       ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile', 'f_lancamentos_pj_cortes');

delete from mart.resumo_mensal
 where tabela in ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile', 'f_lancamentos_pj_cortes');

delete from cfg.perfil_tabela
 where tabela in ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile', 'f_lancamentos_pj_cortes');

delete from cfg.fonte_carga
 where tabela_destino in
       ('f_vendas_agile_pj_cortes', 'f_devolucao_pj_agile', 'f_lancamentos_pj_cortes');

drop table mart.f_vendas_agile_pj_cortes;
drop table mart.f_devolucao_pj_agile;
drop table mart.f_lancamentos_pj_cortes;
