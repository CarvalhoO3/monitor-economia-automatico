-- Visão mensal: junta as 4 séries num painel com uma linha por mês.
-- A meta Selic é diária: fica o último valor do mês (a meta em vigor no fim do mês).
-- As outras três já são mensais (data no dia 1).
DROP VIEW IF EXISTS mensal;
CREATE VIEW mensal AS
WITH selic_dia AS (
    SELECT substr(data, 1, 7) AS mes, valor,
           ROW_NUMBER() OVER (PARTITION BY substr(data, 1, 7) ORDER BY data DESC) AS ordem
    FROM observacoes
    WHERE codigo = 432
)
SELECT s.mes,
       s.valor AS selic,
       MAX(CASE WHEN o.codigo = 24364 THEN o.valor END) AS ibc_br,
       MAX(CASE WHEN o.codigo = 21112 THEN o.valor END) AS inadimplencia,
       MAX(CASE WHEN o.codigo = 29037 THEN o.valor END) AS endividamento
FROM selic_dia s
LEFT JOIN observacoes o
       ON o.codigo <> 432 AND substr(o.data, 1, 7) = s.mes
WHERE s.ordem = 1
GROUP BY s.mes, s.valor;
