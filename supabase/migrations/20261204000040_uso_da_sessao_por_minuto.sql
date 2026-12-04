-- Migration 40 — o último uso da sessão de login é gravado no máximo uma vez por minuto.
--
-- Por quê: seg.usar_sessao roda no commit de todo pedido autenticado (app/core/db.py), e os
-- cartões de uma tela chegam juntos: cada um fazia um UPDATE na mesma linha de
-- seg.sessao_uso, e os UPDATEs esperavam a trava um do outro. Com o último uso de menos de
-- 1 minuto, nada muda: só o primeiro pedido de cada minuto grava.
--
-- Efeito: a sessão pode terminar até 1 minuto antes do limite da pessoa (4 h viram, no
-- pior caso, 3 h 59 min). A renovação (seg.renovar_sessao) continua gravando sempre.
--
-- Pode aplicar a qualquer momento: a API não muda (mesma assinatura, create or replace
-- mantém os grants).

create or replace function seg.usar_sessao(p_sessao_id uuid, p_id_autenticacao uuid)
returns void
language sql
volatile
security definer
set search_path = ''
as $$
    update seg.sessao_uso s
       set ultimo_uso = now()
     where s.sessao_id = p_sessao_id
       and s.id_autenticacao = p_id_autenticacao
       and s.ultimo_uso > now() - seg.limite_sessao(p_id_autenticacao)
       and s.ultimo_uso <= now() - interval '1 minute';
$$;
