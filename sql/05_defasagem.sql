-- Em quantos meses a mudança da Selic aparece nos outros indicadores?
-- Para cada defasagem k de 0 a 24 meses, correlação de Pearson entre:
--   x = quanto a Selic mudou em 12 meses no mês t
--   y = quanto o indicador mudou em 12 meses no mês t + k
-- Variações em 12 meses (e não níveis) evitam correlação falsa só por tendência.
-- Mostra associação no histórico, não prova causa. raiz() é registrada pelo analise.py.
WITH RECURSIVE defasagens(k) AS (
    SELECT 0 UNION ALL SELECT k + 1 FROM defasagens WHERE k < 24
),
numerada AS (
    SELECT mes, selic, ibc_br, inadimplencia, endividamento,
           ROW_NUMBER() OVER (ORDER BY mes) AS t
    FROM mensal
),
variacoes AS (
    SELECT t, mes,
           selic - LAG(selic, 12) OVER (ORDER BY t) AS d_selic,
           100.0 * (ibc_br / LAG(ibc_br, 12) OVER (ORDER BY t) - 1) AS d_ibc_br,
           inadimplencia - LAG(inadimplencia, 12) OVER (ORDER BY t) AS d_inadimplencia,
           endividamento - LAG(endividamento, 12) OVER (ORDER BY t) AS d_endividamento
    FROM numerada
),
pares AS (
    SELECT d.k, 'inadimplencia' AS indicador, x.d_selic AS x, y.d_inadimplencia AS y
    FROM defasagens d JOIN variacoes x JOIN variacoes y ON y.t = x.t + d.k
    UNION ALL
    SELECT d.k, 'ibc_br', x.d_selic, y.d_ibc_br
    FROM defasagens d JOIN variacoes x JOIN variacoes y ON y.t = x.t + d.k
    UNION ALL
    SELECT d.k, 'endividamento', x.d_selic, y.d_endividamento
    FROM defasagens d JOIN variacoes x JOIN variacoes y ON y.t = x.t + d.k
),
somas AS (
    SELECT indicador, k, COUNT(*) AS n,
           SUM(x) AS sx, SUM(y) AS sy, SUM(x * x) AS sxx, SUM(y * y) AS syy, SUM(x * y) AS sxy
    FROM pares
    WHERE x IS NOT NULL AND y IS NOT NULL
    GROUP BY indicador, k
)
SELECT indicador, k AS defasagem_meses, n AS meses_comparados,
       ROUND((n * sxy - sx * sy) / (raiz(n * sxx - sx * sx) * raiz(n * syy - sy * sy)), 3) AS correlacao
FROM somas
ORDER BY indicador, k;
