-- O que fizeram a inadimplência, a atividade e o endividamento depois de cada ciclo de alta.
-- Ponto de partida: o mês anterior ao primeiro aumento do ciclo.
-- Janela: os 36 meses seguintes (ou até o último dado, no ciclo atual).
-- Só entram ciclos que começaram depois do início da série de inadimplência (mar/2011).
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
),
altas AS (
    SELECT ciclo, MIN(data) AS inicio, MAX(data) AS fim, ROUND(SUM(variacao), 2) AS alta_pp,
           -- mês de partida = mês anterior ao primeiro aumento
           strftime('%Y-%m', date(MIN(data), 'start of month', '-1 month')) AS mes_base
    FROM numeradas
    WHERE direcao = 'alta'
    GROUP BY ciclo
),
janela AS (
    SELECT a.ciclo, m.mes, m.inadimplencia, m.ibc_br, m.endividamento,
           (CAST(substr(m.mes, 1, 4) AS INTEGER) * 12 + CAST(substr(m.mes, 6, 2) AS INTEGER))
         - (CAST(substr(a.mes_base, 1, 4) AS INTEGER) * 12 + CAST(substr(a.mes_base, 6, 2) AS INTEGER)) AS meses_depois
    FROM altas a
    JOIN mensal m ON m.mes >= a.mes_base
    WHERE m.mes <= strftime('%Y-%m', date(a.mes_base || '-01', '+36 months'))
),
pico AS (
    SELECT ciclo, mes AS mes_pico, inadimplencia AS inad_pico, meses_depois AS meses_ate_pico
    FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY ciclo ORDER BY inadimplencia DESC, mes) AS ordem
          FROM janela WHERE inadimplencia IS NOT NULL)
    WHERE ordem = 1
)
SELECT a.ciclo, a.inicio, a.fim, a.alta_pp, a.mes_base,
       b.selic AS selic_base,
       b.inadimplencia AS inad_base,
       p.mes_pico, p.inad_pico, p.meses_ate_pico,
       ROUND(p.inad_pico - b.inadimplencia, 2) AS inad_subiu_pp,
       (SELECT MAX(mes) FROM janela j WHERE j.ciclo = a.ciclo AND j.inadimplencia IS NOT NULL) AS ultimo_mes_janela,
       ROUND(100.0 * ((SELECT ibc_br FROM janela j WHERE j.ciclo = a.ciclo AND j.meses_depois = 12) / b.ibc_br - 1), 2)
           AS ibc_var_12m_pct,
       ROUND((SELECT endividamento FROM janela j WHERE j.ciclo = a.ciclo AND j.meses_depois = 12) - b.endividamento, 2)
           AS endiv_var_12m_pp
FROM altas a
JOIN mensal b ON b.mes = a.mes_base
JOIN pico p ON p.ciclo = a.ciclo
WHERE b.inadimplencia IS NOT NULL
ORDER BY a.inicio;
