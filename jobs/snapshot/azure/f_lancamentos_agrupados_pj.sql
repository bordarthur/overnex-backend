-- PJ Cortes — lançamentos agrupados da DRE (view no Azure SQL Database).
--
-- NÃO roda no Supabase: crie no Azure SQL (SSMS ou Query editor do portal), no banco que o
-- snapshot lê. O snapshot copia a view como as outras tabelas (SELECT *, variável TABELAS
-- do GitHub), e a carga grava em mart.f_lancamentos_agrupados_pj (migration 18, fonte em
-- supabase/producao/pj_cortes_lancamentos_agrupados.sql).
--
-- É a view do Power BI da PJ (Fabric) adaptada ao Azure SQL: as datas das fontes são texto
-- e passam por TRY_CONVERT nos formatos 23, 103 e 112 (o que não casa vira NULL).
--
-- Valor: com o sinal do resultado (receita positiva, custo e despesa negativos).
--
-- De-para (09/12/2026): todo bloco que lê o d_De_Para_PJ_Cortes pega só as linhas com
-- [Entra ou Sai] = 'E'; código com S, ou sem linha no de-para, fica fora da view.
--
-- Inadimplência (09/12/2026): a DRE do Power BI deduz todo mês 0,40% da receita bruta como
-- "Inadimplência" (conferido em 03/11/2026 contra o export da DRE realizada de 2026). Antes
-- a API fazia essa conta pelo parâmetro dre.inadimplencia do Supabase; agora ela está aqui,
-- no CTE Inadimplencia: −0,004 × a soma do grupo 100 (receita bruta) de cada empresa e mês,
-- na conta 110.01.02 (Provisão para Devedores Duvidosos, nas deduções), no 1º dia do mês.
-- Mês com receita bruta zero ou negativa fica sem provisão. Não cadastre de novo o
-- dre.inadimplencia no Supabase: a provisão contaria duas vezes.
--
-- A CONFERIR (regra igual à do Fabric, só marcada aqui):
-- - a conta 301001 sai da regra geral só se o Id_LANN dela estiver na lista de exclusão
--   (o '301001' da lista de contas está comentado) e também entra no bloco "Fretes e
--   Retorno": se não estiver, conta duas vezes;
-- - a conta 301002 entra no bloco "Juro de cliente"; se o Id_LANN dela for 160.01.04,
--   entra também no bloco seguinte (Id_LANN = '160.01.04').

CREATE OR ALTER VIEW dbo.f_Lancamentos_Agrupados_PJ
AS

/*
  Ajuste: todas as colunas de data nas fontes são NVARCHAR.
  Cada data é convertida explicitamente para DATE, tentando:
    23  -> aaaa-mm-dd  (também cobre aaaa-mm-ddTHH:MM:SS via LEFT 10)
    103 -> dd/mm/aaaa
    112 -> aaaammdd
  Valores que não casam com nenhum formato viram NULL (não quebram a view).
*/

WITH Base AS (

    -------------------------------------------------------------------
    -- LANÇAMENTOS  (f_Lancamentos_PJ_Cortes)
    -------------------------------------------------------------------
    SELECT
        L.Empresa                                 AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(L.Data_de_Competencia, 10), 23),
                 TRY_CONVERT(DATE, LEFT(L.Data_de_Competencia, 10), 103),
                 TRY_CONVERT(DATE, LEFT(L.Data_de_Competencia, 10), 112)) AS Data,
        CASE
            WHEN L.Tipo = 'E'
                 THEN L.Valor_Regime_de_Competencia
            ELSE L.Valor_Regime_de_Competencia * -1
        END                                       AS Valor,
        L.Id_Descritivo                           AS [ID Descritivo],
        'Lancamentos_PJ'                          AS Fonte
    FROM f_Lancamentos_PJ_Cortes AS L
  --  WHERE L.Id_Descritivo NOT IN ('160.01.04')

    UNION ALL

    -------------------------------------------------------------------
    -- DEVOLUÇÃO  (f_Devolucao_PJ)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(D.en_dataemissao, 10), 23),
                 TRY_CONVERT(DATE, LEFT(D.en_dataemissao, 10), 103),
                 TRY_CONVERT(DATE, LEFT(D.en_dataemissao, 10), 112)) AS Data,
        D.en_valortotal * -1                      AS Valor,
        '110.02.01'                               AS [ID Descritivo],
        'Devolucao_PJ'                            AS Fonte
    FROM f_Devolucao_PJ AS D
    LEFT JOIN d_Bitem_PJ B
        ON B.en_codigoproduto = D.en_codigoproduto

    UNION ALL

    -------------------------------------------------------------------
    -- DESPESAS (REGRA GERAL)  (f_Despesas_PJ + d_Plano_Contas)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * PC.Fator                    AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ'                             AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    LEFT JOIN d_Plano_Contas PC
        ON PC.Id_Descritivo = DP.Id_LANN
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      AND DP.Id_LANN NOT IN (
        '120.01.01',   -- 330.01.01
        '100.02.03',   -- 310.03.01
        '100.02.02',   -- 310.03.01
        '100.01.17',   -- 310.03.01
        '120.03.03',   -- 330.02.42 & 330.02.43
        '140.01.22',
        '210.01.01','110.01.01',
        '110.03.04',
        '120.01.01',
        '120.01.52',
        '120.03.09',
        '120.04.02',
        '130.01.01',
        '140.01.01',
        '140.01.02',
        '140.01.03',
        '140.01.04',
        '140.01.05',
        '140.01.06',
        '140.01.09',
        '140.01.10','140.01.12','140.01.13',
        '140.01.16',--'140.02.17',
        '140.01.18','140.01.20','140.01.21','140.01.23',
        '200.01.01', '160.01.01', '160.01.04'
        --'140.01.15', '140.01.19'
      )
      AND DE.en_codigoplanocliente NOT IN (
        '300012','301002','301017','100016',
        '301013','893006','893009', '201015'--,'301001'
      )

    UNION ALL

    SELECT
        '1 PJ Cortes'                             AS Empresa,
        X.Dt                                      AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ'                             AS Fonte
    FROM f_Despesas_PJ DE
    CROSS APPLY (
        SELECT COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                        TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                        TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Dt
    ) X
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    LEFT JOIN d_Plano_Contas PC
        ON PC.Id_Descritivo = DP.Id_LANN
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      AND X.Dt >= '2025-01-01'          -- antes era comparação de texto
      AND DP.Id_LANN IN (
        '120.01.103'
      )

    UNION ALL

    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datpag, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datpag, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datpag, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ'                             AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    LEFT JOIN d_Plano_Contas PC
        ON PC.Id_Descritivo = DP.Id_LANN
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      AND DP.Id_LANN IN (
        '210.01.01'
      )

    UNION ALL

    -------------------------------------------------------------------
    -- JURO DE CLIENTE (160.01.01)  (f_Despesas_PJ)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ Juro de Cliente'             AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      --AND DP.Id_LANN = '160.01.01'
      AND DE.en_codigoplanocliente = '301002'

    UNION ALL

    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ Juro de Cliente'             AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      AND DP.Id_LANN = '160.01.04'

    UNION ALL

    -------------------------------------------------------------------
    -- JURO DE FINANCIAMENTO (Codigo 893009)  (f_Despesas_PJ)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesa_PJ Juros de Financiamento'       AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      AND DE.en_codigoplanocliente = '893009'

    UNION ALL

    -------------------------------------------------------------------
    -- PROLABORE (140.01.22)  (f_Despesas_PJ + d_Plano_Contas)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * PC.Fator                    AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ Prolabore'                   AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    LEFT JOIN d_Plano_Contas PC
        ON PC.Id_Descritivo = DP.Id_LANN
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_datemi IS NOT NULL
      AND DP.Id_LANN = '140.01.22'

    UNION ALL

    -------------------------------------------------------------------
    -- FOLHA DE PAGAMENTO GERENCIAL  (f_Folha_PJ_Cortes)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(F.[Data], 10), 23),
                 TRY_CONVERT(DATE, LEFT(F.[Data], 10), 103),
                 TRY_CONVERT(DATE, LEFT(F.[Data], 10), 112)) AS Data,
        F.Valor * -1                              AS Valor,
        F.Id_Descritivo                           AS [ID Descritivo],
        'Folha_PJ_Cortes'                         AS Fonte
    FROM f_Folha_PJ_Cortes AS F
    WHERE F.[Data] IS NOT NULL

    UNION ALL

    -------------------------------------------------------------------
    -- VENDAS - RECEITA DE VENDAS  (f_Vendas_PJ)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(V.en_dataemissao, 10), 23),
                 TRY_CONVERT(DATE, LEFT(V.en_dataemissao, 10), 103),
                 TRY_CONVERT(DATE, LEFT(V.en_dataemissao, 10), 112)) AS Data,
        V.en_valortotal                           AS Valor,
        B.id_secao                                AS [ID Descritivo],
        'Vendas_PJ'                               AS Fonte
    FROM f_Vendas_PJ AS V
    LEFT JOIN d_Bitem_PJ B
       ON B.en_codigoproduto = V.en_codigoproduto

    UNION ALL

    -------------------------------------------------------------------
    -- VENDAS - CMV  (f_Vendas_PJ)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        V.Data                                    AS Data,
        V.CMV_Calculado                           AS Valor,
        V.Secao                                   AS [ID Descritivo],
        'CMV_PJ'                                  AS Fonte
    FROM (
        SELECT
            DATEFROMPARTS(YEAR(XV.Dt), MONTH(XV.Dt), 1)                      AS Data,
            B.id_secao_cmv                                                   AS Secao,
            -(
                CAST(SUM(VV.en_custototal) AS FLOAT)
                / NULLIF(CAST(SUM(VV.en_valortotal) AS FLOAT), 0)
            )
            * (
                CAST(SUM(VV.en_valortotal) AS DECIMAL(38,10))
                - ISNULL(CAST(MAX(D.Devolucao) AS DECIMAL(38,10)), 0)
            )                                                                AS CMV_Calculado
        FROM f_Vendas_PJ VV
        CROSS APPLY (
            SELECT COALESCE(TRY_CONVERT(DATE, LEFT(VV.en_dataemissao, 10), 23),
                            TRY_CONVERT(DATE, LEFT(VV.en_dataemissao, 10), 103),
                            TRY_CONVERT(DATE, LEFT(VV.en_dataemissao, 10), 112)) AS Dt
        ) XV
        LEFT JOIN d_Bitem_PJ B
            ON B.en_codigoproduto = VV.en_codigoproduto
        LEFT JOIN (
            SELECT
                DATEFROMPARTS(YEAR(XD.Dt), MONTH(XD.Dt), 1)                  AS Data,
                B2.id_secao_cmv                                              AS Secao,
                SUM(D.en_valortotal)                                         AS Devolucao
            FROM f_Devolucao_PJ D
            CROSS APPLY (
                SELECT COALESCE(TRY_CONVERT(DATE, LEFT(D.en_dataemissao, 10), 23),
                                TRY_CONVERT(DATE, LEFT(D.en_dataemissao, 10), 103),
                                TRY_CONVERT(DATE, LEFT(D.en_dataemissao, 10), 112)) AS Dt
            ) XD
            LEFT JOIN d_Bitem_PJ B2
                ON B2.en_codigoproduto = D.en_codigoproduto
            GROUP BY DATEFROMPARTS(YEAR(XD.Dt), MONTH(XD.Dt), 1), B2.id_secao_cmv
        ) D ON D.Secao = B.id_secao_cmv
           AND D.Data  = DATEFROMPARTS(YEAR(XV.Dt), MONTH(XV.Dt), 1)
        GROUP BY DATEFROMPARTS(YEAR(XV.Dt), MONTH(XV.Dt), 1), B.id_secao_cmv
    ) V

    UNION ALL

    -------------------------------------------------------------------
    -- VENDAS - RECEITA DE VENDAS  (f_Vendas_Agile_PJ_Cortes)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(VA.en_dataemissao, 10), 23),
                 TRY_CONVERT(DATE, LEFT(VA.en_dataemissao, 10), 103),
                 TRY_CONVERT(DATE, LEFT(VA.en_dataemissao, 10), 112)) AS Data,
        VA.en_valortotal                          AS Valor,
        B.id_secao                                AS [ID Descritivo],
        'Vendas_PJ Agile'                         AS Fonte
    FROM f_Vendas_Agile_PJ_Cortes AS VA
    LEFT JOIN d_Bitem_PJ B
       ON B.en_codigoproduto = VA.en_codigoproduto
    WHERE VA.en_codigoproduto IS NOT NULL

    UNION ALL

    -------------------------------------------------------------------
    -- VENDAS - CMV  (f_Vendas_Agile_PJ_Cortes)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(VA.en_dataemissao, 10), 23),
                 TRY_CONVERT(DATE, LEFT(VA.en_dataemissao, 10), 103),
                 TRY_CONVERT(DATE, LEFT(VA.en_dataemissao, 10), 112)) AS Data,
        VA.en_custototal * -1                     AS Valor,
        B.id_secao_cmv                            AS [ID Descritivo],
        'Vendas_Agile_PJ CMV'                     AS Fonte
    FROM f_Vendas_Agile_PJ_Cortes AS VA
    LEFT JOIN d_Bitem_PJ B
       ON B.en_codigoproduto = VA.en_codigoproduto

    UNION ALL

    -------------------------------------------------------------------
    -- DEVOLUÇÃO  (f_Devolucao_PJ_Agile)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DA.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DA.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DA.en_datemi, 10), 112)) AS Data,
        DA.en_VALTOT * -1                         AS Valor,
        DA.Id_Descritivo                          AS [ID Descritivo],
        'Devolucao_PJ'                            AS Fonte
    FROM f_Devolucao_PJ_Agile AS DA
    LEFT JOIN d_Bitem_PJ B
        ON B.en_codigoproduto = DA.en_codigo

    UNION ALL

    -------------------------------------------------------------------
    -- FRETES E RETORNO  (f_Despesas_PJ)
    -------------------------------------------------------------------
    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ Fretes e Retorno'            AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DP.Id_LANN IN ('100.02.02')

    UNION ALL

    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ Fretes e Retorno'            AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DP.Id_LANN IN ('100.02.03')

    UNION ALL

    SELECT
        '1 PJ Cortes'                             AS Empresa,
        COALESCE(TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 23),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 103),
                 TRY_CONVERT(DATE, LEFT(DE.en_datemi, 10), 112)) AS Data,
        DE.en_valor * -1                          AS Valor,
        DP.Id_LANN                                AS [ID Descritivo],
        'Despesas_PJ Fretes e Retorno'            AS Fonte
    FROM f_Despesas_PJ DE
    LEFT JOIN d_De_Para_PJ_Cortes DP
        ON DP.en_codigoplanocliente = DE.en_codigoplanocliente
    WHERE DP.[Entra ou Sai] = 'E'          -- só o que entra, pelo de-para
      AND DE.en_codigoplanocliente IN ('301001')
),

-----------------------------------------------------------------------
-- INADIMPLÊNCIA (provisão de 0,4% da receita bruta, como a DRE do Power BI)
--   receita bruta = soma do grupo 100 da empresa no mês (vendas menos fretes e
--   retorno); a provisão entra negativa na 110.01.02, no 1º dia do mês.
-----------------------------------------------------------------------
Inadimplencia AS (
    SELECT
        B.Empresa                                 AS Empresa,
        DATEFROMPARTS(YEAR(B.Data), MONTH(B.Data), 1) AS Data,
        SUM(B.Valor) * -0.004                     AS Valor,
        '110.01.02'                               AS [ID Descritivo],
        'Provisao Inadimplencia'                  AS Fonte
    FROM Base AS B
    WHERE B.Data IS NOT NULL
      AND B.[ID Descritivo] LIKE '100.%'
    GROUP BY
        B.Empresa,
        DATEFROMPARTS(YEAR(B.Data), MONTH(B.Data), 1)
    HAVING SUM(B.Valor) > 0
),

Tudo AS (
    SELECT Empresa, Data, Valor, [ID Descritivo], Fonte FROM Base
    UNION ALL
    SELECT Empresa, Data, Valor, [ID Descritivo], Fonte FROM Inadimplencia
)

-----------------------------------------------------------------------
-- Agregação final
-----------------------------------------------------------------------
SELECT
    Empresa,
    Data,
    [ID Descritivo] as Id_Descritivo,
    SUM(Valor) AS Valor
FROM Tudo
GROUP BY
    Empresa,
    Data,
    [ID Descritivo];
GO
