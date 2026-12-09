-- PJ Cortes — regras da DRE próprias da PJ (produção), em cfg.parametro_cliente.
--
-- NÃO é migration: rode no SQL Editor depois de publicar a API que lê estes parâmetros
-- (antes, eles ficam parados). Pode rodar mais de uma vez: troca os valores.
--
-- 1. dre.contas_fora: contas que a DRE da PJ não mostra (nem no realizado nem no orçado).
--    120.03.22 Premiações (C) — PJ 330.02.45 "Premiação (Custo)", no custo de pessoal: fora
--    a pedido do usuário em 03/11/2026 (o Power BI também não a mostra; R$ 784 mil em 2026).
--    Para tirar outra conta, acrescente o Id_Descritivo do plano padrão na lista (um código
--    de nível 2, como "180.01", tira tudo dentro dele).
--
-- 2. dre.inadimplencia SAI (09/12/2026): a provisão de 0,40% da receita bruta na 110.01.02
--    passou para a view do Azure (jobs/snapshot/azure/f_lancamentos_agrupados_pj.sql) e
--    chega pronta em mart.f_lancamentos_agrupados_pj. O parâmetro é apagado aqui para a API
--    não somar a provisão de novo; não o cadastre outra vez para a PJ.
--
-- Para mudar um valor a partir de um mês, insira outra linha com vigente_de nesse mês: vale
-- a de vigente_de mais recente até o mês. As telas guardam a resposta por até 15 min.

begin;

delete from cfg.parametro_cliente p
 using cfg.cliente c
 where p.cliente_id = c.id
   and c.slug = 'pj-cortes'
   and p.chave = 'dre.inadimplencia';

insert into cfg.parametro_cliente (cliente_id, chave, valor, vigente_de)
select c.id, p.chave, p.valor, date '2020-01-01'
  from cfg.cliente c
 cross join (values
        ('dre.contas_fora',   '{"contas": ["120.03.22"]}'::jsonb)
       ) p (chave, valor)
 where c.slug = 'pj-cortes'
on conflict (cliente_id, chave, vigente_de) do update set valor = excluded.valor;

commit;
