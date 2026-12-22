-- PJ Cortes — logística a partir da planilha exportada do Power BI ("pj dados entregas.xlsx",
-- 11/12/2026), enquanto o DW não manda as entregas (dbo_f_entregas chegou vazio) (produção).
--
-- NÃO é migration: rode no SQL Editor do Supabase DEPOIS da migration 44 e de os arquivos
-- estarem no bucket (manual/pj-cortes/*.parquet, gerados pelo script de conversão da
-- planilha). Pode rodar mais de uma vez.
--
-- ATENÇÃO (22/12/2026): os arquivos de manual/pj-cortes/ no bucket CONTINUAM com as datas um
-- ano à frente, e o mart voltou às originais com o pj_cortes_logistica_datas_originais.sql.
-- Rodar este arquivo de novo religa as fontes, e a carga seguinte DESFAZ a correção: depois
-- dela, rode o pj_cortes_logistica_datas_originais.sql outra vez.
--
-- O que os arquivos têm:
-- - f_entregas: um pedido por linha (aba pf_Entregas: carga = "Carga-Veiculo", pedido =
--   "sequenciaPedido", cliente = "ID Cliente"), com as datas UM ANO À FRENTE (2025 → 2026,
--   2026 → 2027), a pedido do usuário: a planilha vai de out/2025 a mai/2026. As chegadas
--   depois da data da carga ficam no mart, e a tela só mostra o que chegou até a carga: elas
--   vão aparecendo com o passar dos dias. A capacidade do caminhão é de referência por tipo
--   (VAN 2 t, 3/4 4 t, GENÉRICO 4 t, TOCO 8 t, BITRUCK 12 t): a planilha não a traz;
-- - d_rotas: as cidades de cada rota (aba pf_rotas);
-- - d_veiculos: tipo e placa (da pf_Entregas). Sem d_motorista: a planilha não tem os nomes
--   (a tela mostra "Motorista <código>").
--
-- ORDEM:
-- 1. este arquivo (PARTE 1, antes da carga): cadastra as 3 fontes, ativas. Pode rodar inteiro;
-- 2. a carga (Run workflow no diario.yml ou a carga local);
-- 3. pj_cortes_logistica_planilha_2.sql (PARTE 2, depois da carga): a conferência e, com as 3
--    fontes `ok`, o update que desliga as fontes.
-- Quando o DW mandar as entregas: trocar estas fontes pelas do arquivo compartilhado
-- (dataflow/dbo_f_entregas/..., arquivo_compartilhado, coluna_empresa EMPRESA) e rodar a
-- carga, que troca as linhas da PJ.

-- =========================================================================================
-- PARTE 1 — antes da carga: as 3 fontes da PJ (a PARTE 2 está em pj_cortes_logistica_planilha_2.sql)
-- =========================================================================================

begin;

insert into cfg.fonte_carga
    (cliente_id, tipo, caminho_bucket, tabela_destino, coluna_empresa, contem_dado_nominal,
     colunas_modelo, ativo)
select c.id, 'tabela', 'manual/pj-cortes/' || v.tabela || '.parquet', v.tabela, 'EMPRESA',
       v.nominal, '{}'::jsonb, true
  from cfg.cliente c
 cross join (values
        ('f_entregas', false),
        ('d_rotas',    false),
        ('d_veiculos', false)
       ) v (tabela, nominal)
 where c.slug = 'pj-cortes'
on conflict (cliente_id, tabela_destino) do update
   set caminho_bucket      = excluded.caminho_bucket,
       coluna_empresa      = excluded.coluna_empresa,
       contem_dado_nominal = excluded.contem_dado_nominal,
       ativo               = true;

-- conferência
do $$
begin
    if (select count(*) from cfg.fonte_carga f
          join cfg.cliente c on c.id = f.cliente_id and c.slug = 'pj-cortes'
         where f.caminho_bucket like 'manual/pj-cortes/%' and f.ativo) <> 3 then
        raise exception 'esperava 3 fontes da logística da PJ';
    end if;
end
$$;

commit;
