-- PJ Cortes — logística pela planilha do Power BI, PARTE 2: depois da carga (produção).
--
-- NÃO é migration: rode no SQL Editor DEPOIS da PARTE 1 (pj_cortes_logistica_planilha_1.sql)
-- e da carga. Rode primeiro só a conferência (2a). Com as 3 fontes `ok`, rode o update (2b):
-- desliga as fontes; o dado fica no mart e a tela continua a vê-lo (a API acha a tabela pela
-- fonte, ativa ou não). Sem desligar, a carga agendada marca `erro` todo dia ("snapshot não
-- foi renovado"), porque o arquivo não muda. Com alguma fonte em `erro`, não rode o 2b: veja
-- a mensagem.

-- =========================================================================================
-- PARTE 2 — depois da carga
-- =========================================================================================

-- 2a. conferência: as 3 fontes com status `ok` (com `erro`, pare aqui e veja a mensagem)
select f.tabela_destino, cf.status, cf.linhas_lidas, cf.linhas_gravadas, cf.mensagem
  from cfg.fonte_carga f
  join cfg.cliente c on c.id = f.cliente_id and c.slug = 'pj-cortes'
  left join lateral (select * from mart.carga_fonte x where x.fonte_id = f.id
                      order by x.id desc limit 1) cf on true
 where f.caminho_bucket like 'manual/pj-cortes/%';

-- 2b. só com as 3 `ok`: desliga as fontes (o dado fica no mart e na tela)
update cfg.fonte_carga f
   set ativo = false
  from cfg.cliente c
 where c.id = f.cliente_id and c.slug = 'pj-cortes'
   and f.caminho_bucket like 'manual/pj-cortes/%';
