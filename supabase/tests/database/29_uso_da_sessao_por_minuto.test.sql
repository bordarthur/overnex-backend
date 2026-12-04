-- Migration 40: o pedido autenticado grava o último uso no máximo uma vez por minuto; a
-- sessão parada continua sem voltar. Ana: Cliente principal, 4 h.
begin;

create extension if not exists pgtap with schema extensions;
grant usage on schema extensions to api_site;

select plan(4);

insert into seg.sessao_uso (sessao_id, id_autenticacao, ultimo_uso) values
    -- usada há 20 s: o pedido não grava de novo
    ('5e000000-0000-4000-8000-0000000000c1', '0d000000-0000-4000-8000-00000000000a', now() - interval '20 seconds'),
    -- usada há 2 min: grava
    ('5e000000-0000-4000-8000-0000000000c2', '0d000000-0000-4000-8000-00000000000a', now() - interval '2 minutes'),
    -- parada há 5 h: não volta
    ('5e000000-0000-4000-8000-0000000000c3', '0d000000-0000-4000-8000-00000000000a', now() - interval '5 hours');

set local role api_site;
select lives_ok(
    $$select seg.usar_sessao('5e000000-0000-4000-8000-0000000000c1', '0d000000-0000-4000-8000-00000000000a'),
             seg.usar_sessao('5e000000-0000-4000-8000-0000000000c2', '0d000000-0000-4000-8000-00000000000a'),
             seg.usar_sessao('5e000000-0000-4000-8000-0000000000c3', '0d000000-0000-4000-8000-00000000000a')$$,
    'api_site registra o uso das três'
);
reset role;

select ok((select ultimo_uso < now() - interval '10 seconds' from seg.sessao_uso
            where sessao_id = '5e000000-0000-4000-8000-0000000000c1'),
          'usada há menos de 1 minuto: não grava de novo');
select ok((select ultimo_uso = now() from seg.sessao_uso
            where sessao_id = '5e000000-0000-4000-8000-0000000000c2'),
          'usada há mais de 1 minuto: grava');
select ok((select ultimo_uso < now() - interval '4 hours' from seg.sessao_uso
            where sessao_id = '5e000000-0000-4000-8000-0000000000c3'),
          'parada há mais que o limite: o pedido não a revive');

select * from finish();
rollback;
