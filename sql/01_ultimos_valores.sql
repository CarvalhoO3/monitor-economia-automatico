-- Último valor de cada indicador e a variação em 12 meses (LAG de 12 linhas na série mensal).
-- Cada indicador usa o próprio último mês disponível: as séries saem com atrasos diferentes.
WITH longa AS (
    SELECT 'selic' AS indicador, mes, selic AS valor FROM mensal
    UNION ALL SELECT 'ibc_br', mes, ibc_br FROM mensal
    UNION ALL SELECT 'inadimplencia', mes, inadimplencia FROM mensal
    UNION ALL SELECT 'endividamento', mes, endividamento FROM mensal
),
com_lag AS (
    SELECT indicador, mes, valor,
           LAG(valor, 1) OVER (PARTITION BY indicador ORDER BY mes)  AS valor_mes_anterior,
           LAG(valor, 12) OVER (PARTITION BY indicador ORDER BY mes) AS valor_12m_antes,
           LAG(mes, 12) OVER (PARTITION BY indicador ORDER BY mes)   AS mes_12m_antes,
           ROW_NUMBER() OVER (PARTITION BY indicador ORDER BY mes DESC) AS ordem
    FROM longa
    WHERE valor IS NOT NULL
)
SELECT indicador, mes AS ultimo_mes, valor, valor_mes_anterior, mes_12m_antes, valor_12m_antes,
       ROUND(valor - valor_12m_antes, 2) AS variacao_12m_pp,
       ROUND(100.0 * (valor / valor_12m_antes - 1), 2) AS variacao_12m_pct
FROM com_lag
WHERE ordem = 1
ORDER BY CASE indicador WHEN 'selic' THEN 1 WHEN 'ibc_br' THEN 2 WHEN 'inadimplencia' THEN 3 ELSE 4 END;
