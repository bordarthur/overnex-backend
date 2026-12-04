-- Migration 38 — acesso por pessoa do Cliente usuário.
--
-- Por quê: decisão de 04/12/2026. Numa mesma empresa, cada pessoa com o perfil Cliente
-- usuário pode ver painéis diferentes. Na matriz da Gestão, a coluna "Cliente usuário" vira
-- uma coluna por pessoa. Admin BORD, Consultor por carteira e Cliente principal continuam
-- valendo por perfil (cfg.perfil_tela do perfil fixo do cliente), como desde a migration 25.
--
--   - seg.usuario_tela: as marcas da pessoa (vê o painel e "vê nomes", no ve_dado_nominal,
--     como em cfg.perfil_tela), por cliente. A chave estrangeira vai para o vínculo
--     (seg.usuario_cliente): tirar a pessoa da empresa (ou apagá-la) apaga as marcas dela ali.
--     Desativar não apaga: ao reativar, ela volta com as mesmas marcas.
--   - seg.telas_da_pessoa(usuario, cliente): as telas ligadas no cliente que a pessoa vê, com
--     o dado nominal. Admin: todas as ligadas. Cliente usuário: as marcas dela (as do perfil
--     fixo `cliente_usuario` deixam de valer). Os outros: os perfis do vínculo. Perfil livre
--     antigo (cfg.perfil_acesso.perfil null, só no seed local) continua valendo para quem o
--     tem. É o único lugar da regra: seg.contexto_acesso (a checagem) e o menu de
--     GET /api/sessao a usam.
--   - seg.contexto_acesso: create or replace, mesmo retorno; `perfis_tela` sai de
--     seg.telas_da_pessoa.
--   - trocar a pessoa de perfil apaga as marcas dela (gatilho em seg.usuario): ao voltar a
--     Cliente usuário, volta sem nada. Pessoa nova e empresa nova na pessoa começam sem
--     nenhuma marca (nada as cria).
--   - conversão: cada Cliente usuário que já existe recebe, em cada empresa dele, as marcas
--     que o perfil fixo tinha ali (vê e vê nomes). As linhas do perfil fixo `cliente_usuario`
--     em cfg.perfil_tela ficam (a API publicada antes desta migration ainda monta o menu por
--     elas), mas não valem mais na checagem; a API nova não as grava nem as mostra.
--
-- A API nova depende desta migration (lê seg.usuario_tela e seg.telas_da_pessoa): aplique
-- antes. A API publicada antes dela continua funcionando depois: a checagem já usa as marcas
-- copiadas (as mesmas do perfil), e a matriz antiga ainda grava no perfil, sem efeito para o
-- Cliente usuário até a API nova subir.

-- ---------------------------------------------------------------------------
-- 1. seg.usuario_tela
-- ---------------------------------------------------------------------------

create table seg.usuario_tela (
    usuario_id      uuid not null,
    cliente_id      uuid not null,
    codigo_tela     text not null check (codigo_tela ~ '^[A-Z]{2,5}-[0-9]{2}$'),
    ve_dado_nominal boolean not null default false,
    primary key (usuario_id, cliente_id, codigo_tela),
    foreign key (usuario_id, cliente_id)
        references seg.usuario_cliente (usuario_id, cliente_id) on delete cascade
);

comment on table seg.usuario_tela is
    'Painéis que a pessoa do perfil Cliente usuário vê em cada cliente (matriz da Gestão, '
    'coluna por pessoa). Sem linha, não vê. Só vale para quem tem o perfil cliente_usuario.';
comment on column seg.usuario_tela.ve_dado_nominal is
    'A chave "vê nomes" da pessoa no painel (ou o dado nominal das telas que exigem).';

alter table seg.usuario_tela enable row level security;
alter table seg.usuario_tela force row level security;

revoke all on seg.usuario_tela from public;
-- a marca de nomes troca por delete + insert, como em cfg.perfil_tela
grant select, insert, delete on seg.usuario_tela to api_site;

-- a própria pessoa lê as marcas dela (checagem e menu)
create policy api_site_select on seg.usuario_tela
    for select to api_site
    using (usuario_id = seg.usuario_atual());

create policy api_site_admin_select on seg.usuario_tela
    for select to api_site using ((select seg.eh_admin()));
create policy api_site_admin_insert on seg.usuario_tela
    for insert to api_site with check ((select seg.eh_admin()));
create policy api_site_admin_delete on seg.usuario_tela
    for delete to api_site using ((select seg.eh_admin()));

-- ---------------------------------------------------------------------------
-- 2. seg.telas_da_pessoa
-- ---------------------------------------------------------------------------

create function seg.telas_da_pessoa(p_usuario_id uuid, p_cliente_id uuid)
returns table (codigo_tela text, ve_dado_nominal boolean)
language sql
stable
security invoker
set search_path = ''
as $$
    -- admin: toda tela ligada, com dado nominal
    select ct.codigo_tela, true
      from cfg.cliente_tela ct
      join seg.usuario u on u.id = p_usuario_id and u.perfil = 'admin'
     where ct.cliente_id = p_cliente_id
       and ct.ligada
    union all
    select m.codigo_tela, bool_or(m.ve_dado_nominal)
      from (
            -- os perfis do vínculo, menos o fixo do Cliente usuário
            select pt.codigo_tela, pt.ve_dado_nominal
              from seg.usuario_perfil up
              join cfg.perfil_acesso p on p.id = up.perfil_id
              join cfg.perfil_tela pt on pt.perfil_id = up.perfil_id
             where up.usuario_id = p_usuario_id
               and up.cliente_id = p_cliente_id
               and p.perfil is distinct from 'cliente_usuario'
            union all
            -- Cliente usuário: as marcas da pessoa
            select ut.codigo_tela, ut.ve_dado_nominal
              from seg.usuario_tela ut
              join seg.usuario u on u.id = ut.usuario_id and u.perfil = 'cliente_usuario'
             where ut.usuario_id = p_usuario_id
               and ut.cliente_id = p_cliente_id
           ) m
      join cfg.cliente_tela ct
        on ct.cliente_id = p_cliente_id
       and ct.codigo_tela = m.codigo_tela
       and ct.ligada
     where not exists (
            select 1 from seg.usuario a where a.id = p_usuario_id and a.perfil = 'admin')
     group by m.codigo_tela
$$;

comment on function seg.telas_da_pessoa(uuid, uuid) is
    'Telas ligadas no cliente que a pessoa vê, com o dado nominal: admin, todas; Cliente '
    'usuário, as marcas dela (seg.usuario_tela); os outros, os perfis do vínculo.';

revoke all on function seg.telas_da_pessoa(uuid, uuid) from public;
grant execute on function seg.telas_da_pessoa(uuid, uuid) to api_site;

-- ---------------------------------------------------------------------------
-- 3. seg.contexto_acesso: perfis_tela por seg.telas_da_pessoa (o resto como na 35)
-- ---------------------------------------------------------------------------

create or replace function seg.contexto_acesso(
    p_id_autenticacao uuid,
    p_codigo_tela     text default null,
    p_cliente         text default null
)
returns table (
    usuario_id  uuid,
    ativo       boolean,
    -- [{"cliente_id", "papel"}] dos vínculos com cliente ativo (admin: vazio)
    vinculos    jsonb,
    -- {"<cliente_id>": ve_dado_nominal} do cliente escolhido, se p_codigo_tela está ligada
    -- nele e a pessoa a vê (seg.telas_da_pessoa; admin: basta estar ligada, e vem true)
    perfis_tela jsonb,
    -- [{"cliente_id", "empresa_id", "setor"}] das unidades liberadas no cliente escolhido,
    -- na ordem nome, id (setor null = não definido)
    empresas    jsonb,
    -- seg.usuario.perfil
    perfil      text,
    -- cliente escolhido: o de p_cliente (slug), se o usuário pode abri-lo; sem p_cliente, o
    -- único vínculo de quem tem um só; senão null
    cliente_id  uuid,
    -- setores das unidades liberadas no cliente escolhido, sem repetir; vazio = nenhuma
    -- unidade com setor, ou sem cliente
    setores     text[]
)
language plpgsql
volatile
security invoker
set search_path = ''
as $$
#variable_conflict use_column
declare
    v_id       uuid;
    v_ativo    boolean;
    v_perfil   text;
    v_cliente  uuid;
    v_empresas jsonb;
begin
    select r.id, r.ativo into v_id, v_ativo
      from seg.resolver_usuario(p_id_autenticacao) r;

    perform set_config('app.usuario_id', coalesce(v_id::text, ''), true);
    perform set_config('app.cliente_id', '', true);

    if v_id is null or not v_ativo then
        return query
        select v_id, coalesce(v_ativo, false), '[]'::jsonb, '{}'::jsonb, '[]'::jsonb,
               null::text, null::uuid, '{}'::text[];
        return;
    end if;

    select u.perfil into v_perfil from seg.usuario u where u.id = v_id;

    -- cfg.cliente só mostra os clientes que o usuário pode abrir (seg.clientes_vinculados)
    if p_cliente is not null then
        select c.id into v_cliente
          from cfg.cliente c
         where c.slug = p_cliente
           and c.ativo;
    elsif v_perfil <> 'admin' then
        select v.id into v_cliente
          from seg.clientes_vinculados() as v (id)
         where (select count(*) from seg.clientes_vinculados()) = 1;
    end if;

    -- daqui em diante o RLS só mostra o cliente escolhido
    perform set_config('app.cliente_id', coalesce(v_cliente::text, ''), true);

    if v_perfil = 'admin' then
        select jsonb_agg(
                   jsonb_build_object('cliente_id', e.cliente_id, 'empresa_id', e.id,
                                      'setor', e.setor)
                   order by e.nome, e.id)
          into v_empresas
          from cfg.empresa e
         where e.cliente_id = v_cliente;
    else
        select jsonb_agg(
                   jsonb_build_object('cliente_id', ue.cliente_id, 'empresa_id', ue.empresa_id,
                                      'setor', e.setor)
                   order by e.nome, e.id)
          into v_empresas
          from seg.usuario_empresa ue
          join cfg.empresa e on e.id = ue.empresa_id and e.cliente_id = ue.cliente_id
         where ue.usuario_id = v_id
           and ue.cliente_id = v_cliente;
    end if;
    v_empresas := coalesce(v_empresas, '[]'::jsonb);

    return query
    select
        v_id,
        true,
        coalesce((
            select jsonb_agg(
                       jsonb_build_object('cliente_id', uc.cliente_id, 'papel', uc.papel)
                       order by uc.cliente_id)
              from seg.usuario_cliente uc
              join cfg.cliente c on c.id = uc.cliente_id and c.ativo
             where uc.usuario_id = v_id
               and v_perfil <> 'admin'
        ), '[]'::jsonb),
        coalesce((
            select jsonb_build_object(v_cliente::text, t.ve_dado_nominal)
              from seg.telas_da_pessoa(v_id, v_cliente) t
             where v_cliente is not null
               and t.codigo_tela = p_codigo_tela
        ), '{}'::jsonb),
        v_empresas,
        v_perfil,
        v_cliente,
        coalesce((
            select array_agg(distinct x.setor order by x.setor)
              from jsonb_to_recordset(v_empresas) as x (setor text)
             where x.setor is not null
        ), '{}'::text[]);
end
$$;
comment on function seg.contexto_acesso(uuid, text, text) is
    'Define app.usuario_id e app.cliente_id (o cliente escolhido pelo slug, entre os que o '
    'usuário pode abrir) e devolve o perfil, os vínculos, se a tela está liberada à pessoa no '
    'cliente escolhido (seg.telas_da_pessoa), as unidades liberadas nele (com o setor de cada '
    'uma) e os setores delas, numa chamada (checagem de acesso da API).';

-- create or replace mantém os grants; repetidos por clareza
revoke all on function seg.contexto_acesso(uuid, text, text) from public;
grant execute on function seg.contexto_acesso(uuid, text, text) to api_site;

-- ---------------------------------------------------------------------------
-- 4. trocar de perfil apaga as marcas da pessoa
-- ---------------------------------------------------------------------------

-- SECURITY DEFINER: o CLI de cadastro também troca perfil (conexão administrativa), e as
-- marcas precisam sair em qualquer caminho. Só apaga as linhas da própria pessoa alterada.
create function seg.perfil_trocado()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    delete from seg.usuario_tela ut where ut.usuario_id = new.id;
    return new;
end
$$;

comment on function seg.perfil_trocado() is
    'Apaga as marcas de painel da pessoa (seg.usuario_tela) quando o perfil dela muda.';

revoke all on function seg.perfil_trocado() from public;

create trigger usuario_perfil_trocado
    after update of perfil on seg.usuario
    for each row
    when (old.perfil is distinct from new.perfil)
    execute function seg.perfil_trocado();

-- ---------------------------------------------------------------------------
-- 5. conversão: cada Cliente usuário recebe as marcas que o perfil tinha em cada empresa
-- ---------------------------------------------------------------------------

insert into seg.usuario_tela (usuario_id, cliente_id, codigo_tela, ve_dado_nominal)
select up.usuario_id, up.cliente_id, pt.codigo_tela, pt.ve_dado_nominal
  from seg.usuario u
  join seg.usuario_perfil up on up.usuario_id = u.id
  join cfg.perfil_acesso p on p.id = up.perfil_id and p.perfil = 'cliente_usuario'
  join cfg.perfil_tela pt on pt.perfil_id = p.id
 where u.perfil = 'cliente_usuario'
on conflict do nothing;

-- conferência: ninguém perdeu nem ganhou tela com a troca
do $$
begin
    if exists (
        select 1
          from seg.usuario u
          join seg.usuario_perfil up on up.usuario_id = u.id
          join cfg.perfil_acesso p on p.id = up.perfil_id and p.perfil = 'cliente_usuario'
          join cfg.perfil_tela pt on pt.perfil_id = p.id
         where u.perfil = 'cliente_usuario'
           and not exists (
                select 1
                  from seg.usuario_tela ut
                 where ut.usuario_id = u.id
                   and ut.cliente_id = up.cliente_id
                   and ut.codigo_tela = pt.codigo_tela
                   and ut.ve_dado_nominal = pt.ve_dado_nominal)
    ) then
        raise exception 'faltou copiar marca do perfil Cliente usuário para alguma pessoa';
    end if;
    if exists (
        select 1
          from seg.usuario_tela ut
          join seg.usuario u on u.id = ut.usuario_id
         where u.perfil <> 'cliente_usuario'
    ) then
        raise exception 'marca de pessoa em quem não é Cliente usuário';
    end if;
end
$$;
