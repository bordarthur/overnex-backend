-- Dispara o diario.yml (snapshot, demo e carga) às 09:00 de Fortaleza pelo pg_cron do Supabase.
--
-- Por quê: desde 14/11/2026 o agendador do GitHub atrasa o `schedule` do diario.yml em até
-- 17 h (rodadas às 23h e 0h20 de Brasília) e descarta algumas (nenhuma carga em 10/12/2026).
-- O pg_cron chama a API do GitHub (workflow_dispatch), e a rodada começa em segundos. O
-- schedule do GitHub fica no diario.yml como reserva, às 11:17, e o job `verificar` o faz
-- parar se a carga já deu certo (.github/scripts/diario_ja_rodou.py).
--
-- Não é migration de propósito: no `supabase db reset` e nos bancos de teste, ele faria cada
-- banco local disparar o workflow de produção. Roda à mão no SQL Editor do projeto de produção,
-- como `postgres`. Pode rodar de novo: o cron.schedule com o mesmo nome troca o agendamento.
--
-- ANTES de rodar:
--   1. Criar no GitHub um fine-grained personal access token: só o repositório
--      bordarthur/overnex-backend, permissão "Actions: Read and write" e nada mais. Separado do
--      GITHUB_CONVITES_TOKEN da API, para revogar um sem derrubar o outro. Ele vence: anote a
--      data e troque antes (passo 3 abaixo).
--   2. Guardar o token no Vault, numa consulta separada (NÃO salve o token neste arquivo nem
--      numa consulta salva do SQL Editor):
--        select vault.create_secret('<token>', 'github_actions_token',
--                                   'GitHub: dispara o diario.yml (Actions: Read and write)');
--   3. Para trocar o token depois:
--        select vault.update_secret(
--          (select id from vault.secrets where name = 'github_actions_token'), '<token novo>');
--
-- Conferência e desligar: consultas comentadas no fim do arquivo.

-- 1. Extensões (no Supabase, o pg_cron fica em pg_catalog e o pg_net em extensions).
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

-- 2. O agendamento: 12:00 UTC = 09:00 em Fortaleza (UTC-3 o ano todo; o pg_cron é em UTC).
--    O pedido ao GitHub é assíncrono (pg_net): o job do cron dá "succeeded" assim que o pedido
--    entra na fila. A resposta do GitHub (204 = aceito) fica em net._http_response por ~6 h.
--    Sem o token no Vault, o job falha com a mensagem abaixo em cron.job_run_details.
select cron.schedule(
    'overnex-diario',
    '0 12 * * *',
    $cron$
    do $do$
    declare
        v_token text;
    begin
        select decrypted_secret
          into v_token
          from vault.decrypted_secrets
         where name = 'github_actions_token';
        if v_token is null or v_token = '' then
            raise exception 'overnex-diario: o segredo github_actions_token não está no Vault';
        end if;
        perform net.http_post(
            url := 'https://api.github.com/repos/bordarthur/overnex-backend/actions/workflows/diario.yml/dispatches',
            headers := jsonb_build_object(
                'Authorization', 'Bearer ' || v_token,
                'Accept', 'application/vnd.github+json',
                'X-GitHub-Api-Version', '2022-11-28',
                'User-Agent', 'overnex-pg-cron',
                'Content-Type', 'application/json'
            ),
            -- origem=agendado: a carga trata a rodada como agendada (EXIGIR_SNAPSHOT_NOVO)
            body := jsonb_build_object(
                'ref', 'main',
                'inputs', jsonb_build_object('origem', 'agendado')
            ),
            timeout_milliseconds := 10000
        );
    end
    $do$;
    $cron$
);

-- 3. Conferência (rode à parte).
--
-- O agendamento:
--   select jobid, jobname, schedule, active from cron.job where jobname = 'overnex-diario';
--
-- Teste na hora, sem esperar as 09:00 (dispara o diario.yml de verdade: snapshot, demo e carga):
--   select cron.schedule('overnex-diario-teste', '* * * * *',
--          (select command from cron.job where jobname = 'overnex-diario'));
--   -- espere 1 minuto e desligue o teste:
--   select cron.unschedule('overnex-diario-teste');
--
-- As últimas execuções do cron (status e erro do comando):
--   select d.start_time, d.status, d.return_message
--     from cron.job_run_details d
--     join cron.job j on j.jobid = d.jobid
--    where j.jobname like 'overnex-diario%'
--    order by d.start_time desc limit 10;
--
-- A resposta do GitHub (204 = workflow disparado; 401 = token errado ou vencido; 404 = token
-- sem acesso ao repositório ou sem a permissão Actions):
--   select id, created, status_code, error_msg, left(content, 300) as conteudo
--     from net._http_response
--    order by created desc limit 10;
--
-- Desligar (o schedule do GitHub volta a ser o único disparo, com os atrasos):
--   select cron.unschedule('overnex-diario');
