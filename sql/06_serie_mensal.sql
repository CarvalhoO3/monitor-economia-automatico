-- Série mensal completa para os gráficos e o painel, com a variação em 12 meses de cada indicador.
SELECT mes, selic, ibc_br, inadimplencia, endividamento,
       ROUND(selic - LAG(selic, 12) OVER (ORDER BY mes), 2) AS selic_var_12m_pp,
       ROUND(100.0 * (ibc_br / LAG(ibc_br, 12) OVER (ORDER BY mes) - 1), 2) AS ibc_br_var_12m_pct,
       ROUND(inadimplencia - LAG(inadimplencia, 12) OVER (ORDER BY mes), 2) AS inadimplencia_var_12m_pp,
       ROUND(endividamento - LAG(endividamento, 12) OVER (ORDER BY mes), 2) AS endividamento_var_12m_pp
FROM mensal
ORDER BY mes;
