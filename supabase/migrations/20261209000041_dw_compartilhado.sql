-- Migration 41 — DW com as empresas de todos os clientes: arquivo compartilhado e de-para
-- de colunas na carga.
--
-- Por quê: desde 09/12/2026, as tabelas do DW no Azure deixaram de ser uma por cliente
-- (dbo.f_Vendas_PJ, dbo.d_Cliente_PJ…) e passaram a juntar todas as empresas numa tabela só
-- (dbo.f_Vendas, dbo.d_Cliente…), com a coluna EMPRESA dizendo de qual unidade é cada
-- linha. Algumas colunas também mudaram de nome (en_numdoc → en_numdocumento,
-- Id_Descritivo → "ID Descritivo"…) ou saíram (CodConta no fluxo, id_secao no d_bitem).
--
-- 1. arquivo_compartilhado: a fonte guarda só as linhas cujo valor de coluna_empresa está no
--    cfg.mapa_empresa do cliente; as outras são descartadas antes de tudo (resumo mensal e
--    janela de datas incluídos). Valor que não está no mapa de NENHUM cliente vira aviso em
--    mart.carga_fonte.mensagem; nenhuma linha do cliente no arquivo faz a fonte falhar, com
--    o mart intacto. Cada cliente tem a sua fonte com o mesmo caminho_bucket; a carga baixa
--    o arquivo uma vez só.
-- 2. de_para_colunas: coluna do mart → coluna do arquivo, só as que diferem. Valor null = a
--    coluna saiu do arquivo e fica vazia no mart. As tabelas do mart e a API não mudam (o
--    front e a API leem pelos nomes do mart, que nunca se renomeiam).
--
-- Pode aplicar a qualquer momento: as colunas nascem sem efeito e a carga de hoje continua
-- igual. A carga nova (jobs/carga) precisa desta migration: aplique-a antes de publicá-la.

alter table cfg.fonte_carga
    add column arquivo_compartilhado boolean not null default false,
    add column de_para_colunas       jsonb   not null default '{}'::jsonb;

comment on column cfg.fonte_carga.arquivo_compartilhado is
    'Tipo tabela: o arquivo traz linhas de vários clientes; entram só as linhas cujo valor de '
    'coluna_empresa está em cfg.mapa_empresa do cliente. Exige coluna_empresa.';
comment on column cfg.fonte_carga.de_para_colunas is
    'Tipo tabela: coluna do mart → coluna do arquivo, só as que diferem. Null = a coluna não '
    'vem no arquivo e fica vazia. coluna_empresa, coluna_data e colunas_modelo usam os nomes '
    'do mart.';

alter table cfg.fonte_carga
    add constraint fonte_carga_arquivo_compartilhado_check
        check (not arquivo_compartilhado or coluna_empresa is not null),
    add constraint fonte_carga_de_para_colunas_check
        check (jsonb_typeof(de_para_colunas) = 'object'
               and (de_para_colunas = '{}'::jsonb or tipo = 'tabela'));
