-- Migration 39 — tira as funções de sessão de 3 argumentos (migration 21).
--
-- Por quê: a migration 28 trocou o limite de sessão passado pela API pelo limite do cadastro
-- da pessoa (funções de 2 argumentos) e deixou as de 3 argumentos "para a API antiga
-- continuar funcionando até a nova subir; uma migration futura as remove". A API não as
-- chama desde 10/11/2026, mas o api_site ainda podia executá-las, e com elas o limite é
-- quem chama que diz: seg.renovar_sessao(..., '100 years') renovaria uma sessão parada, e
-- seg.iniciar_sessao(..., '0') apagaria a sessão de todo mundo. Sem elas, o limite só sai
-- do banco (seg.limite_sessao).
--
-- Efeito em produção: nenhum na API publicada (só usa as de 2 argumentos). Pode aplicar a
-- qualquer momento.

drop function seg.iniciar_sessao(uuid, uuid, interval);
drop function seg.usar_sessao(uuid, uuid, interval);
drop function seg.renovar_sessao(uuid, uuid, interval);
