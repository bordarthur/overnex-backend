-- Migration 45 — mart.carga_fonte.pendencia: o aviso de uma carga que deu certo, mas pede
-- ação de alguém.
--
-- Por quê: a auditoria de 16/12/2026 (OV-05) mostrou que, num arquivo compartilhado, as
-- linhas de uma unidade sem cadastro em cfg.mapa_empresa (ou sem a coluna de empresa) eram
-- descartadas com um aviso em mart.carga_fonte.mensagem, junto dos avisos de rotina (janela
-- de datas, linhas de outros clientes descartadas, resumo gravado). A Gestão só mostra a
-- mensagem de fonte com erro: a fonte aparecia "ok", sem observação, e uma unidade nova
-- podia ficar de fora sem ninguém ver.
--
-- A carga (jobs/carga) passa a gravar aqui só o que pede ação, em contagens (unidade sem
-- cadastro, linhas sem empresa, resumo mensal não calculado). Os códigos das unidades
-- continuam só na mensagem, que a Gestão não mostra em fonte ok: num arquivo compartilhado,
-- eles podem ser de outra empresa. A Gestão mostra a fonte em "atenção" com a pendência.
--
-- Aplique antes de publicar a API e a carga novas: as duas leem ou gravam a coluna.
-- A coluna herda os grants e as políticas de RLS da tabela (api_site lê, carga grava).

alter table mart.carga_fonte
    add column pendencia text;

comment on column mart.carga_fonte.pendencia is
    'Carga ok que pede ação (unidade sem cadastro em cfg.mapa_empresa, linhas sem empresa, '
    'resumo mensal não calculado), em contagens, sem os códigos. Null = nada a fazer. '
    'Mostrada na Gestão; os detalhes ficam em mensagem.';
