# Monitor da economia: juros, inadimplência e endividamento

[English version](README.en.md)

A Selic subiu de 10,50% para 15,00% entre set/24 e jun/25. A inadimplência das pessoas físicas no crédito livre estava em 5,65% antes da primeira alta e chegou a 8,20% em out/26, o maior nível desde que a série começou, em mar/11. No histórico, a correlação é mais forte quando a inadimplência é comparada com a Selic de 7 meses antes.

Quem quiser ver sem rodar nada tem o [painel online](https://carvalhoo3.github.io/monitor-economia-automatico/painel.html), que se refaz sozinho toda segunda-feira.

![Meta Selic e inadimplência das pessoas físicas desde 2022, com o ciclo de alta sombreado](graficos/ciclo_atual.png)

A pergunta que guiou o projeto: a inadimplência das famílias acompanha as altas dos juros, e com quantos meses de distância? Os números desta página são da carga de 07/12/2026 e saem de `resultados/numeros.json`.

## O que o robô faz toda segunda

```mermaid
flowchart LR
    A[GitHub Actions<br/>segunda, 9h] --> B[atualizar.py<br/>baixa só o que é novo]
    B --> C{Conferência<br/>datas, vazios, faixa,<br/>buracos, saltos}
    C -- falhou --> X[para sem gravar<br/>execução fica vermelha]
    C -- passou --> D[(SQLite<br/>upsert)]
    D --> E[analise.py<br/>consultas SQL]
    E --> F[CSVs, gráficos,<br/>painel.html, README]
    F --> G[commit automático]
```

O `atualizar.py` olha até que data o banco já tem cada série e pede à API do Banco Central só o pedaço novo, relendo uma janela para pegar revisões: 2 meses na Selic e 24 meses na inadimplência e no endividamento. O IBC-Br dessazonalizado vem inteiro toda vez, porque o ajuste sazonal mexe na série toda. A Selic diária é pedida em blocos de 9 anos, já que a API recusa pedidos maiores. Cada pedido tem 30 s de tempo limite e até 4 tentativas, esperando 2, 4 e 8 s entre elas.

Antes de gravar, cada série passa por uma conferência: data inválida, valor não numérico, data repetida com valor diferente, série mensal fora do dia 1, mês faltando no meio e valor fora da faixa esperada derrubam a série inteira. Salto grande de um mês para o outro vira alerta. Se uma série falha, nada dela é gravado e o script sai com código 1, e a automação não publica.

A tabela `cargas` guarda o que aconteceu em cada execução. Na carga de 07/12 o banco tinha 9.476 linhas; a segunda execução do dia releu as janelas de revisão e não achou nada novo, que é o esperado de uma carga incremental.

O arquivo [`.github/workflows/atualizar.yml`](.github/workflows/atualizar.yml) agenda tudo para segunda às 12h UTC (9h em Brasília), aceita disparo manual, guarda o banco em cache entre execuções e só faz commit se algo mudou. Usa apenas a API pública do BC, sem chave nem segredo.

## Onde os 7 meses aparecem no SQL

São oito arquivos em [`sql/`](sql/). O `00` cria a visão `mensal` (Selic do fim do mês ao lado das outras três séries), e os outros sete geram um CSV cada em `resultados/`.

Para comparar ciclos de juros eu precisava numerar cada ciclo de alta e de corte. Duas janelas em sequência resolvem: `LAG` acha cada mudança da meta, e uma soma acumulada abre um ciclo novo sempre que a direção vira. Trecho de [`04_resposta_ciclos_alta.sql`](sql/04_resposta_ciclos_alta.sql):

```sql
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
```

A defasagem sai de [`05_defasagem.sql`](sql/05_defasagem.sql): uma CTE recursiva gera k de 0 a 24, `LAG(..., 12)` calcula a mudança de 12 meses e a correlação de Pearson é montada com somas, porque o SQLite não tem `CORR()`. Comparo variações de 12 meses em vez de níveis para que duas séries que só sobem com o tempo não pareçam ligadas.

## Quanto dá para confiar no número

Das 25 defasagens testadas, a de 7 meses tem a maior correlação: 0,71 em 176 meses. O `analise.py` refaz essa conta no pandas e para se ela não bater com a do SQL.

Numa regressão linear simples, cada 1 ponto a mais de alta da Selic em 12 meses vem junto com 0,17 ponto a mais de inadimplência 7 meses depois, e a Selic explica 51% da variação (R²).

Os 176 meses enganam, porque janelas de 12 meses que se sobrepõem quase repetem a informação do mês vizinho. Por isso refiz a correlação 12 vezes, cada uma com um único mês por ano: ela ficou entre 0,65 e 0,76. E calculei o intervalo de 95% contando só 14 anos independentes (transformação de Fisher): vai de 0,29 a 0,90. É largo, mas o lado de baixo continua positivo. Tudo em `resultados/08_estatistica.csv`.

## Conclusões que o script reescreve

O bloco abaixo é trocado pelo `analise.py` a cada atualização.

<!-- CONCLUSOES:INICIO -->
1. Ciclo atual: a meta Selic subiu 4,50 pontos, de 10,50% para 15,00% ao ano, em 7 decisões do Copom entre set/24 e jun/25. Os cortes começaram em mar/26: 5 decisões, somando 1,25 ponto a menos, até 13,75% em dez/26.
2. Inadimplência: nas pessoas físicas, no crédito livre, passou de 5,65% em ago/24 (mês anterior à primeira alta) para 8,20% em out/26, 2,55 pontos a mais em 26 meses, e ainda não tinha parado de subir no último dado. O último dado (8,20% em out/26) é o maior nível desde o início da série, em mar/11.
3. Defasagem: foram testadas 25 defasagens (0 a 24 meses) entre a mudança de 12 meses da Selic e a mudança de 12 meses da inadimplência depois. A maior correlação foi com 7 meses (0,71 em 176 meses), e fica perto disso entre 5 e 10 meses. A conta mede o quanto as duas séries andaram juntas desde mar/11; renda, emprego e regras de crédito também pesam na inadimplência. Numa regressão simples, cada 1 ponto a mais de alta da Selic em 12 meses vem junto com 0,17 ponto a mais de inadimplência 7 meses depois (R² de 51%). Refeita só com um mês por ano, para não contar a mesma janela duas vezes, a correlação fica entre 0,65 e 0,76. Contando só 14 anos independentes, o intervalo de 95% da correlação vai de 0,29 a 0,90: largo, mas sempre positivo.
4. Ciclos anteriores: no ciclo que começou em mar/21 (alta de 11,75 pontos), a inadimplência foi de 4,13% para 6,47% em 27 meses; no de abr/13 (alta de 7,00 pontos), ela não passou dos 6,64% do início nos 36 meses seguintes. Nem toda alta de juros veio acompanhada de alta da inadimplência.
5. Atividade e endividamento: o IBC-Br dessazonalizado estava em 109,8 em set/26, +0,9% em 12 meses e 1,3% abaixo do pico de mai/26. A associação com a Selic é mais fraca na atividade (correlação de -0,37 com 6 meses). O endividamento das famílias estava em 50,0% da renda de 12 meses em set/26 (+0,9 ponto em 12 meses), perto do máximo da série, 50,1% em ago/26.
6. Uso prático: para quem acompanha risco de crédito, o padrão histórico sugere olhar a inadimplência com uns 7 meses de atraso em relação aos juros. O último dado de inadimplência (out/26) é de 7 meses depois do primeiro corte; se o padrão histórico se repetir, os próximos dados vão mostrar se a inadimplência acompanha os cortes. Análise de dados históricos, sem recomendação de investimento.
<!-- CONCLUSOES:FIM -->

## Para quem decide crédito

Se eu cuidasse da carteira de um banco, uma fintech ou uma loja que vende parcelado, usaria o começo de um ciclo de alta como aviso para revisar limites e provisões nos meses seguintes, sem esperar a inadimplência subir. No ciclo de 2021 ela levou 27 meses para chegar ao pico. O ciclo de 2013 mostra o limite do sinal: a Selic subiu 7,00 pontos e a inadimplência não passou dos 6,64% do início. Para estimar o tamanho da alta é preciso cruzar com emprego e renda, que não estão aqui.

Os cortes começaram em mar/26, e o último dado de inadimplência (out/26) é de 7 meses depois. As próximas cargas vão mostrar se o padrão se repete. É uma leitura de dados históricos, sem recomendação de investimento.

## Onde este monitor pode enganar

- Renda, emprego, regras de crédito e a pandemia também mexem na inadimplência; a correlação mede só o quanto as séries andaram juntas.
- O BC revisa os meses recentes, e o IBC-Br dessazonalizado muda inteiro a cada divulgação. Um número do painel pode mudar uma casa decimal de uma semana para outra.
- As séries chegam com atrasos diferentes: na última carga, a Selic ia até dez/26, a inadimplência até out/26, IBC-Br e endividamento até set/26.
- A Selic mensal é a meta em vigor no último dia do mês, e uma pausa no meio de um ciclo não encerra o ciclo.
- Só três ciclos de alta começaram depois de mar/11, quando a série de inadimplência começa. É pouco para generalizar.

## Decisões e tropeços

Deixei a Selic sempre num gráfico separado, embaixo da inadimplência. Com eixo duplo, qualquer par de linhas parece ligado, dependendo da escala escolhida.

A API devolve a meta Selic já preenchida até a próxima reunião do Copom. Essas datas futuras são descartadas e contadas (2 na última carga), para o painel não mostrar uma decisão que ainda não aconteceu.

O intervalo da correlação entrou depois. A primeira versão só mostrava a faixa de 0,65 a 0,76 das amostras anuais, que diz se o número é estável mas não quanto ele pode variar.

Ao retomar o projeto, o `analise.py` quebrava no fim: o modelo do painel pedia campos sobre os ciclos de 2021 e 2013 que o script nunca calculava. Troquei aquele parágrafo por uma frase que o próprio script monta a partir da tabela de ciclos, para ele não depender de ciclos com data fixa.

## Rodar na sua máquina

Python 3.12:

```bash
pip install -r requirements.txt
python atualizar.py        # primeira vez baixa tudo, cerca de 1 minuto
python analise.py          # consultas, gráficos, painel e conclusões do README
```

O painel abre pelo `index.html` ou com `python -m http.server 8000`. `python atualizar.py --completo` baixa tudo de novo. O banco fica em `dados/`, fora do Git, porque o script o refaz a partir da API.

## Fonte e licença

| Série | Código SGS | O que mede | Página da série |
|---|---|---|---|
| Meta Selic definida pelo Copom | 432 | % ao ano, diária, desde jan/03 | [dadosabertos.bcb.gov.br](https://dadosabertos.bcb.gov.br/dataset/432-taxa-de-juros---meta-selic-definida-pelo-copom) |
| IBC-Br com ajuste sazonal | 24364 | índice de atividade, mensal, desde jan/03 | [dadosabertos.bcb.gov.br](https://dadosabertos.bcb.gov.br/dataset/24364-indice-de-atividade-economica-do-banco-central-ibc-br---com-ajuste-sazonal) |
| Inadimplência das pessoas físicas, crédito livre | 21112 | % da carteira com atraso acima de 90 dias, desde mar/11 | [dadosabertos.bcb.gov.br](https://dadosabertos.bcb.gov.br/dataset/21112-inadimplencia-da-carteira-de-credito-com-recursos-livres---pessoas-fisicas---total) |
| Endividamento das famílias com o SFN | 29037 | % da renda de 12 meses, desde jan/05 | [dadosabertos.bcb.gov.br](https://dadosabertos.bcb.gov.br/dataset/29037-endividamento-das-familias-com-o-sistema-financeiro-nacional-em-relacao-a-renda-acumulada-dos) |

Os dados vêm do Sistema Gerenciador de Séries Temporais (SGS) do Banco Central do Brasil, pela API `api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json`. As páginas das séries no Portal de Dados Abertos do BC trazem a licença Open Data Commons Open Database License (ODbL), que permite reuso citando a fonte. Os dados derivados publicados aqui (os CSVs de `resultados/` e os números embutidos no `painel.html`) seguem sob a mesma licença, a [ODbL](https://opendatacommons.org/licenses/odbl/1-0/).

## Se fosse para o BigQuery

Nada foi criado na nuvem; é o roteiro para quando houver um projeto no Google Cloud. A tabela bruta sai do SQLite e entra no BigQuery assim:

```bash
python -c "import sqlite3, pandas as pd; pd.read_sql('SELECT codigo, data, valor FROM observacoes', sqlite3.connect('dados/monitor.sqlite')).to_csv('observacoes.csv', index=False)"
bq mk --dataset meu_projeto:economia
bq load --source_format=CSV --skip_leading_rows=1 \
  economia.observacoes observacoes.csv codigo:INT64,data:DATE,valor:FLOAT64
```

Em produção, o `atualizar.py` gravaria direto com `MERGE` no lugar do upsert, numa tabela particionada por `data`. `LAG`, `ROW_NUMBER` e a soma acumulada funcionam igual; mudam as funções de data, e a correlação vira `CORR` nativa:

```sql
CREATE OR REPLACE VIEW economia.mensal AS
WITH selic AS (
  SELECT DATE_TRUNC(data, MONTH) AS mes, valor,
         ROW_NUMBER() OVER (PARTITION BY DATE_TRUNC(data, MONTH) ORDER BY data DESC) AS ordem
  FROM economia.observacoes WHERE codigo = 432
)
SELECT s.mes, s.valor AS selic,
       MAX(IF(o.codigo = 24364, o.valor, NULL)) AS ibc_br,
       MAX(IF(o.codigo = 21112, o.valor, NULL)) AS inadimplencia,
       MAX(IF(o.codigo = 29037, o.valor, NULL)) AS endividamento
FROM selic s
LEFT JOIN economia.observacoes o ON o.data = s.mes AND o.codigo <> 432
WHERE s.ordem = 1
GROUP BY s.mes, s.valor;

WITH variacoes AS (
  SELECT mes,
         selic - LAG(selic, 12) OVER (ORDER BY mes) AS d_selic,
         inadimplencia - LAG(inadimplencia, 12) OVER (ORDER BY mes) AS d_inad
  FROM economia.mensal
)
SELECT k, COUNT(*) AS meses, ROUND(CORR(x.d_selic, y.d_inad), 3) AS correlacao
FROM UNNEST(GENERATE_ARRAY(0, 24)) AS k
CROSS JOIN variacoes x
JOIN variacoes y ON y.mes = DATE_ADD(x.mes, INTERVAL k MONTH)
GROUP BY k
ORDER BY k;
```

Ferramentas usadas: Python 3.12 (requests, pandas, matplotlib), SQLite com janelas e CTE recursiva, GitHub Actions e um painel em HTML, CSS e JavaScript sem bibliotecas.

---

Feito por [Luan Carvalho](https://carvalhoo3.github.io/) · [GitHub](https://github.com/CarvalhoO3)
