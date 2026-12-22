-- PJ Cortes — entregas da logística de volta às datas originais (tarefa 18695) (produção).
--
-- NÃO é migration: rode no SQL Editor do Supabase, inteiro, UMA vez, DEPOIS da API que ancora
-- a Logística na última entrega (22/12/2026). Com a API antiga, a tela ficaria vazia: ela só
-- mostra os 30 dias até a carga, e as entregas originais param em maio de 2026.
--
-- Por quê: mart.f_entregas da PJ veio da planilha do Power BI (out/2025 a mai/2026) com as
-- datas um ano à frente (ver pj_cortes_logistica_planilha_1.sql). Aqui en_datapedido,
-- en_datasaida e en_datachegada perdem esse ano. Só muda o cliente de slug pj-cortes; a demo
-- e as outras tabelas ficam como estão.
--
-- ATENÇÃO: os arquivos de manual/pj-cortes/ no bucket CONTINUAM com as datas um ano à frente.
-- Religar essas fontes em cfg.fonte_carga e rodar a carga troca as linhas e DESFAZ esta
-- correção (aí, rode este script de novo).
--
-- Trava: para com erro, sem mudar nada, se a maior en_datachegada for anterior a 2027-01-01
-- (as datas já voltaram) ou se não houver entrega. Se a contagem mudar, também desfaz tudo.
-- Se o DW já estiver mandando as entregas da PJ, não rode: as datas dele são as de verdade.
--
-- O resultado, no fim, tem duas linhas: as datas antes e depois. O esperado é a mesma contagem
-- e cada data um ano menor.

begin;

-- ninguém mais grava na tabela até o commit (a tela continua lendo)
lock table mart.f_entregas in share row exclusive mode;

drop table if exists pg_temp.datas_entregas;
create temp table datas_entregas as
select 1 as ordem, 'antes' as momento, count(*) as entregas,
       min(e."en_datapedido")  as menor_pedido,  max(e."en_datapedido")  as maior_pedido,
       min(e."en_datasaida")   as menor_saida,   max(e."en_datasaida")   as maior_saida,
       min(e."en_datachegada") as menor_chegada, max(e."en_datachegada") as maior_chegada
  from mart.f_entregas e
  join cfg.cliente c on c.id = e._cliente_id
 where c.slug = 'pj-cortes';

-- trava contra rodar duas vezes
do $$
declare
    ultima date := (select maior_chegada from datas_entregas where momento = 'antes');
begin
    if ultima is null then
        raise exception 'nenhuma entrega com data de chegada na PJ Cortes: nada a corrigir';
    end if;
    if ultima < date '2027-01-01' then
        raise exception 'a última chegada é %: as datas já são as originais, nada mudou', ultima;
    end if;
end
$$;

update mart.f_entregas e
   set "en_datapedido"  = (e."en_datapedido"  - interval '1 year')::date,
       "en_datasaida"   = (e."en_datasaida"   - interval '1 year')::date,
       "en_datachegada" = (e."en_datachegada" - interval '1 year')::date
  from cfg.cliente c
 where c.id = e._cliente_id
   and c.slug = 'pj-cortes';

insert into datas_entregas
select 2, 'depois', count(*),
       min(e."en_datapedido"),  max(e."en_datapedido"),
       min(e."en_datasaida"),   max(e."en_datasaida"),
       min(e."en_datachegada"), max(e."en_datachegada")
  from mart.f_entregas e
  join cfg.cliente c on c.id = e._cliente_id
 where c.slug = 'pj-cortes';

-- conferência: a mesma quantidade de entregas
do $$
declare
    antes  bigint := (select entregas from datas_entregas where momento = 'antes');
    depois bigint := (select entregas from datas_entregas where momento = 'depois');
begin
    if antes <> depois then
        raise exception 'a contagem mudou de % para %: nada foi gravado', antes, depois;
    end if;
end
$$;

commit;

select momento, entregas, menor_pedido, maior_pedido, menor_saida, maior_saida,
       menor_chegada, maior_chegada
  from datas_entregas
 order by ordem;
