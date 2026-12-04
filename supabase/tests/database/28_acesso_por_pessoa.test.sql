-- Migration 38: o Cliente usuário vê os painéis marcados para ele (seg.usuario_tela), não os do
-- perfil fixo; os outros perfis não mudam. Só a própria pessoa lê as marcas dela, e só o
-- admin grava; trocar de perfil ou sair da empresa apaga as marcas, desativar não.
begin;

create extension if not exists pgtap with schema extensions;
grant usage on schema extensions to api_site;

select plan(24);

-- Eva: Cliente usuário da Alfa, pelo perfil fixo (o perfil fixo do Cliente usuário da Alfa vê
-- a COM-01; a Eva tem as marcas da VG-01 e da PES-01, esta com "vê nomes")
insert into seg.usuario (id, id_autenticacao, email, nome, tipo, perfil) values
    ('d1000000-0000-4000-8000-0000000000e0', '0d000000-0000-4000-8000-0000000000e0',
     'eva@alfa.example', 'Eva Alfa', 'cliente', 'cliente_usuario');
select seg.definir_vinculos('d1000000-0000-4000-8000-0000000000e0',
                            array['c1000000-0000-4000-8000-00000000000a']::uuid[]);
insert into cfg.perfil_tela (perfil_id, codigo_tela, ve_dado_nominal)
select p.id, 'COM-01', false
  from cfg.perfil_acesso p
 where p.cliente_id = 'c1000000-0000-4000-8000-00000000000a' and p.perfil = 'cliente_usuario';
insert into seg.usuario_tela (usuario_id, cliente_id, codigo_tela, ve_dado_nominal) values
    ('d1000000-0000-4000-8000-0000000000e0', 'c1000000-0000-4000-8000-00000000000a', 'VG-01', false),
    ('d1000000-0000-4000-8000-0000000000e0', 'c1000000-0000-4000-8000-00000000000a', 'PES-01', true),
    -- o Bruno (Cliente usuário da Beta) também tem uma marca
    ('d1000000-0000-4000-8000-00000000000b', 'c1000000-0000-4000-8000-00000000000b', 'COM-03', false);

-- ---------------------------------------------------------------------------
-- a checagem
-- ---------------------------------------------------------------------------
set local role api_site;

select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-0000000000e0', 'VG-01')),
          '{"c1000000-0000-4000-8000-00000000000a": false}'::jsonb,
          'a Eva vê o painel marcado para ela');
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-0000000000e0', 'PES-01')),
          '{"c1000000-0000-4000-8000-00000000000a": true}'::jsonb,
          'e o "vê nomes" vem da marca dela');
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-0000000000e0', 'COM-01')),
          '{}'::jsonb,
          'o que o perfil fixo do Cliente usuário vê não vale mais');
select is((select array_agg(codigo_tela order by codigo_tela)
             from seg.telas_da_pessoa('d1000000-0000-4000-8000-0000000000e0',
                                      'c1000000-0000-4000-8000-00000000000a')),
          array['PES-01', 'VG-01'], 'o menu da Eva são as marcas dela');
select is((select count(*)::int from seg.usuario_tela), 2,
          'a pessoa lê só as marcas dela');
select throws_ok(
    $$insert into seg.usuario_tela (usuario_id, cliente_id, codigo_tela)
      values ('d1000000-0000-4000-8000-0000000000e0', 'c1000000-0000-4000-8000-00000000000a', 'COM-02')$$,
    '42501', null, 'a pessoa não se dá painel');
delete from seg.usuario_tela where codigo_tela = 'VG-01';

-- os outros perfis seguem como antes
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-0000000000c0', 'VG-01', 'padrao-lann-alfa')),
          '{"c1000000-0000-4000-8000-00000000000a": false}'::jsonb,
          'o Consultor vê pelo perfil');
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-00000000000a', 'FIN-03')),
          '{"c1000000-0000-4000-8000-00000000000a": true}'::jsonb,
          'a Ana vê pelo perfil dela');
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-00000000000b', 'FIN-01')),
          '{"c1000000-0000-4000-8000-00000000000b": false}'::jsonb,
          'perfil livre antigo continua valendo para o Cliente usuário que o tem (Bruno, seed)');
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-00000000000b', 'COM-03')),
          '{"c1000000-0000-4000-8000-00000000000b": false}'::jsonb,
          'e as marcas dele também');
-- a função roda com o RLS de quem pergunta (a API a chama para o usuário da requisição)
set local app.usuario_id = 'd1000000-0000-4000-8000-0000000000ad';
set local app.cliente_id = '';
select is((select count(*)::int
             from seg.telas_da_pessoa('d1000000-0000-4000-8000-0000000000ad',
                                      'c1000000-0000-4000-8000-00000000000a')),
          9, 'o admin vê todas as telas ligadas');
select is((select bool_and(ve_dado_nominal)
             from seg.telas_da_pessoa('d1000000-0000-4000-8000-0000000000ad',
                                      'c1000000-0000-4000-8000-00000000000a')),
          true, 'com dado nominal');

reset role;
update cfg.cliente_tela set ligada = false
 where cliente_id = 'c1000000-0000-4000-8000-00000000000a' and codigo_tela = 'VG-01';
set local role api_site;
select is((select perfis_tela from seg.contexto_acesso('0d000000-0000-4000-8000-0000000000e0', 'VG-01')),
          '{}'::jsonb, 'painel desligado não abre, nem com a marca');
reset role;
update cfg.cliente_tela set ligada = true
 where cliente_id = 'c1000000-0000-4000-8000-00000000000a' and codigo_tela = 'VG-01';
select is((select count(*)::int from seg.usuario_tela
            where usuario_id = 'd1000000-0000-4000-8000-0000000000e0'), 2,
          'o delete da própria pessoa não apagou nada');

-- ---------------------------------------------------------------------------
-- gravação: só o admin
-- ---------------------------------------------------------------------------
set local role api_site;
set local app.usuario_id = 'd1000000-0000-4000-8000-00000000000a';
set local app.cliente_id = 'c1000000-0000-4000-8000-00000000000a';
delete from seg.usuario_tela;
select is((select count(*)::int from seg.usuario_tela), 0, 'a Ana não lê as marcas da Eva');

set local app.usuario_id = 'd1000000-0000-4000-8000-0000000000ad';
set local app.cliente_id = '';
select is((select count(*)::int from seg.usuario_tela), 3, 'o admin lê as marcas de todos');
select lives_ok(
    $$insert into seg.usuario_tela (usuario_id, cliente_id, codigo_tela, ve_dado_nominal)
      values ('d1000000-0000-4000-8000-0000000000e0', 'c1000000-0000-4000-8000-00000000000a', 'COM-02', true)$$,
    'o admin marca o painel da pessoa');
select lives_ok(
    $$delete from seg.usuario_tela
       where usuario_id = 'd1000000-0000-4000-8000-0000000000e0' and codigo_tela = 'COM-02'$$,
    'e tira');
select throws_ok(
    $$insert into seg.usuario_tela (usuario_id, cliente_id, codigo_tela)
      values ('d1000000-0000-4000-8000-0000000000e0', 'c1000000-0000-4000-8000-00000000000b', 'VG-01')$$,
    '23503', null, 'só em empresa da pessoa');

-- ---------------------------------------------------------------------------
-- o que apaga as marcas
-- ---------------------------------------------------------------------------
update seg.usuario set ativo = false, desativado_em = now()
 where id = 'd1000000-0000-4000-8000-0000000000e0';
update seg.usuario set ativo = true, desativado_em = null
 where id = 'd1000000-0000-4000-8000-0000000000e0';
select is((select count(*)::int from seg.usuario_tela
            where usuario_id = 'd1000000-0000-4000-8000-0000000000e0'), 2,
          'desativar e reativar não apaga as marcas');

update seg.usuario set nome = 'Eva A.' where id = 'd1000000-0000-4000-8000-0000000000e0';
select is((select count(*)::int from seg.usuario_tela
            where usuario_id = 'd1000000-0000-4000-8000-0000000000e0'), 2,
          'trocar o nome também não');

update seg.usuario set perfil = 'cliente_principal' where id = 'd1000000-0000-4000-8000-0000000000e0';
update seg.usuario set perfil = 'cliente_usuario' where id = 'd1000000-0000-4000-8000-0000000000e0';
select is((select count(*)::int from seg.usuario_tela
            where usuario_id = 'd1000000-0000-4000-8000-0000000000e0'), 0,
          'trocar de perfil apaga: ao voltar, volta sem nada');

select seg.definir_vinculos('d1000000-0000-4000-8000-00000000000b',
                            array['c1000000-0000-4000-8000-00000000000a',
                                  'c1000000-0000-4000-8000-00000000000b']::uuid[]);
select is((select count(*)::int from seg.usuario_tela
            where usuario_id = 'd1000000-0000-4000-8000-00000000000b'), 1,
          'ganhar uma empresa não mexe nas marcas da outra (e a nova começa sem nada)');
select seg.definir_vinculos('d1000000-0000-4000-8000-00000000000b',
                            array['c1000000-0000-4000-8000-00000000000a']::uuid[]);
select is((select count(*)::int from seg.usuario_tela
            where usuario_id = 'd1000000-0000-4000-8000-00000000000b'), 0,
          'sair da empresa apaga as marcas dela');

select * from finish();
rollback;
