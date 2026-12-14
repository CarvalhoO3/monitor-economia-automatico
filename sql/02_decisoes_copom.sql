-- Cada mudança da meta Selic (uma decisão do Copom que mexeu nos juros).
-- LAG compara com o dia anterior; uma sequência de decisões na mesma direção forma um ciclo.
-- O ciclo muda quando a direção inverte (alta depois de baixa ou o contrário).
WITH mudancas AS (
    SELECT data, valor,
           valor - LAG(valor) OVER (ORDER BY data) AS variacao
    FROM observacoes
    WHERE codigo = 432
),
decisoes AS (
    SELECT data, valor - variacao AS de, valor AS para, variacao,
           CASE WHEN variacao > 0 THEN 'alta' ELSE 'baixa' END AS direcao
    FROM mudancas
    WHERE variacao <> 0
),
marcadas AS (
    SELECT *, CASE WHEN direcao = LAG(direcao) OVER (ORDER BY data) THEN 0 ELSE 1 END AS novo_ciclo
    FROM decisoes
)
SELECT data, de, para, ROUND(variacao, 2) AS variacao_pp, direcao,
       SUM(novo_ciclo) OVER (ORDER BY data ROWS UNBOUNDED PRECEDING) AS ciclo
FROM marcadas
ORDER BY data;
