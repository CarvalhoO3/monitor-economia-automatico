-- Um resumo por ciclo de juros: quando começou, quando terminou, de quanto a quanto foi.
-- Reaproveita a lógica de 02 (LAG para achar as decisões e soma acumulada para numerar os ciclos).
WITH mudancas AS (
    SELECT data, valor, valor - LAG(valor) OVER (ORDER BY data) AS variacao
    FROM observacoes WHERE codigo = 432
),
decisoes AS (
    SELECT data, valor, variacao, CASE WHEN variacao > 0 THEN 'alta' ELSE 'baixa' END AS direcao
    FROM mudancas WHERE variacao <> 0
),
numeradas AS (
    SELECT *, SUM(novo) OVER (ORDER BY data ROWS UNBOUNDED PRECEDING) AS ciclo
    FROM (SELECT *, CASE WHEN direcao = LAG(direcao) OVER (ORDER BY data) THEN 0 ELSE 1 END AS novo
          FROM decisoes)
)
SELECT ciclo, direcao,
       MIN(data) AS primeira_decisao,
       MAX(data) AS ultima_decisao,
       COUNT(*) AS decisoes,
       (SELECT n2.valor - n2.variacao FROM numeradas n2 WHERE n2.ciclo = n.ciclo ORDER BY n2.data LIMIT 1)
           AS selic_antes,
       (SELECT n2.valor FROM numeradas n2 WHERE n2.ciclo = n.ciclo ORDER BY n2.data DESC LIMIT 1)
           AS selic_final,
       ROUND(SUM(variacao), 2) AS variacao_total_pp
FROM numeradas n
GROUP BY ciclo, direcao
ORDER BY ciclo;
