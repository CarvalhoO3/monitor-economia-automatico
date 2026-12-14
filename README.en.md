# Economy monitor: interest rates, loan defaults and household debt

[Versão em português](README.md)

Brazil's Selic policy rate went from 10.50% to 15.00% between Sep 2024 and Jun 2025. The default rate on non-earmarked household credit was 5.65% before the first hike and reached 8.20% in Oct 2026, the highest level since the series began in Mar 2011. Historically, the correlation is strongest when defaults are compared with the Selic from 7 months earlier.

The [live dashboard](https://carvalhoo3.github.io/monitor-economia-automatico/painel.html) (in Portuguese) rebuilds itself every Monday.

![Selic and household default rate since 2022](graficos/ciclo_atual.png)

Question: do household defaults track rate hikes, and with how many months of lag? Figures below are from the 07 Dec 2026 load and come from `resultados/numeros.json`.

## What runs every Monday

1. `atualizar.py` pulls four series from the Central Bank of Brazil SGS API (Selic target 432, seasonally adjusted IBC-Br 24364, household default rate 21112, household debt-to-income 29037). It asks only for new data plus a revision window, retries with backoff, checks dates, nulls, ranges, gaps and duplicates, and upserts into SQLite. A series that fails the checks is not written and the run exits with an error.
2. `analise.py` runs the SQL in `sql/` (window functions, `LAG`, a running sum that numbers rate cycles, a recursive CTE for 0 to 24 month lags), checks the SQL correlation against pandas, and rebuilds the charts, the dashboard and the conclusions in the Portuguese README.
3. `.github/workflows/atualizar.yml` schedules both for Monday 12:00 UTC, uses only the public API (no keys or secrets) and commits only when something changed.

## How solid the 7 months is

Out of 25 lags tested, 7 months has the highest correlation: 0.71 over 176 months. A simple regression gives a slope of 0.17 (each extra point of Selic increase over 12 months goes with 0.17 point more default 7 months later) and an R² of 51%. Because overlapping 12-month windows repeat information, I also used one month per year: the correlation stays between 0.65 and 0.76, and the 95% interval with only 14 independent years (Fisher transform) runs from 0.29 to 0.90. Wide, but positive at the low end. Income, jobs and credit rules also move defaults, and only three hiking cycles start after Mar 2011.

## Data and license

Banco Central do Brasil, SGS. Each series page on the [BCB open data portal](https://dadosabertos.bcb.gov.br/dataset/21112-inadimplencia-da-carteira-de-credito-com-recursos-livres---pessoas-fisicas---total) lists the Open Data Commons Open Database License (ODbL). The derived data published here (the CSVs in `resultados/` and the figures embedded in `painel.html`) stay under the same license, the [ODbL](https://opendatacommons.org/licenses/odbl/1-0/). Historical analysis only, not investment advice.

## How to run

Python 3.12.

```bash
pip install -r requirements.txt
python atualizar.py
python analise.py
```

Then open `index.html`, or run `python -m http.server 8000`. The SQLite file in `dados/` stays out of Git and is rebuilt from the API.

---

By [Luan Carvalho](https://carvalhoo3.github.io/) · [GitHub](https://github.com/CarvalhoO3)
