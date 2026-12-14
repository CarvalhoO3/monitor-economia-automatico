-- Registro da última execução do atualizar.py, série por série (o que o painel mostra como "atualizado em").
SELECT c.codigo, s.nome, c.executado_em, c.status, c.pedido_desde, c.recebidas, c.novas, c.revisadas,
       c.futuras_descartadas, c.alertas, c.ultima_data,
       (SELECT COUNT(*) FROM observacoes o WHERE o.codigo = c.codigo) AS linhas_no_banco,
       (SELECT COUNT(DISTINCT executado_em) FROM cargas) AS execucoes_registradas
FROM cargas c
JOIN series s ON s.codigo = c.codigo
WHERE c.executado_em = (SELECT MAX(executado_em) FROM cargas)
ORDER BY c.codigo;
