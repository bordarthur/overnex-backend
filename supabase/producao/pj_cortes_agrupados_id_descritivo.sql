-- PJ Cortes — lançamentos agrupados com a coluna Id_Descritivo de volta (produção).
--
-- NÃO é migration: rode no SQL Editor do Supabase. Pode rodar mais de uma vez.
--
-- Por quê: o pj_cortes_dw_compartilhado.sql (09/12/2026) pôs na fonte f_lancamentos_agrupados
-- o de-para {"Id_Descritivo": "ID Descritivo"}, porque o arquivo do DW trazia a coluna com
-- espaço. Na carga 78 (14/12/2026), o arquivo dbo_f_lancamentos_agrupados.parquet já vem com
-- Empresa, Data, Id_Descritivo e Valor, e a fonte falhou com "colunas faltando: ID
-- Descritivo". Id_Descritivo é o nome da coluna no mart: basta tirar a chave do de-para.
--
-- Depois, rode a carga (ou espere a do dia seguinte) e confira a fonte `ok` na consulta do fim.
-- Se o DW voltar a mandar "ID Descritivo", ponha a chave de volta:
--   de_para_colunas || '{"Id_Descritivo": "ID Descritivo"}'::jsonb

begin;

update cfg.fonte_carga f
   set de_para_colunas = f.de_para_colunas - 'Id_Descritivo'
  from cfg.cliente c
 where c.slug = 'pj-cortes'
   and f.cliente_id = c.id
   and f.tipo = 'tabela'
   and f.tabela_destino = 'f_lancamentos_agrupados';

-- conferência
do $$
begin
    if not exists (select 1
                     from cfg.fonte_carga f
                     join cfg.cliente c on c.id = f.cliente_id and c.slug = 'pj-cortes'
                    where f.tabela_destino = 'f_lancamentos_agrupados') then
        raise exception 'fonte f_lancamentos_agrupados da PJ Cortes não encontrada';
    end if;
    if exists (select 1
                 from cfg.fonte_carga f
                 join cfg.cliente c on c.id = f.cliente_id and c.slug = 'pj-cortes'
                where f.tabela_destino = 'f_lancamentos_agrupados'
                  and f.de_para_colunas ? 'Id_Descritivo') then
        raise exception 'o de-para da fonte ainda tem Id_Descritivo';
    end if;
end $$;

commit;

-- fonte e a última carga dela (depois da próxima carga, status `ok`)
select f.id, f.tabela_destino, f.caminho_bucket, f.de_para_colunas, f.ativo,
       cf.status, cf.linhas_lidas, cf.linhas_gravadas, cf.mensagem
  from cfg.fonte_carga f
  join cfg.cliente c on c.id = f.cliente_id and c.slug = 'pj-cortes'
  left join lateral (select * from mart.carga_fonte x where x.fonte_id = f.id
                      order by x.id desc limit 1) cf on true
 where f.tabela_destino = 'f_lancamentos_agrupados';
