"""
Monitor da economia: como o aperto dos juros se relaciona com a atividade,
a inadimplência e o endividamento das famílias.

O que faz (depois do atualizar.py):
1. Abre dados/monitor.sqlite, cria a visão mensal (sql/00) e roda as consultas
   da pasta sql/, salvando cada resultado em resultados/.
2. Gera os gráficos em graficos/.
3. Escreve resultados/numeros.json, resultados/conclusoes.md, painel.html
   (a partir de painel_modelo.html) e o trecho de conclusões do README.md.
4. Gera linkedin-imagem.png (1080 x 1350), que não vai para o repositório.

Como rodar:  python atualizar.py  e depois  python analise.py
"""
import html
import json
import math
import sqlite3
import sys
from pathlib import Path
from string import Template

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

PASTA = Path(__file__).resolve().parent
BANCO = PASTA / "dados" / "monitor.sqlite"
SQL = PASTA / "sql"
GRAFICOS = PASTA / "graficos"
RESULTADOS = PASTA / "resultados"
SLUG = "monitor-economia-automatico"

TINTA = "#18202D"
GRAFITE = "#475163"
COBALTO = "#2B45D8"
MARCA = "#F2C230"
CINZA = "#9AA2AE"
PAPEL = "#ECEEE9"
FAIXA = "#E3E6EE"   # fundo dos ciclos de alta
CURTOS = {432: "Meta Selic", 24364: "IBC-Br", 21112: "Inadimplência PF", 29037: "Endividamento"}
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()

plt.rcParams.update({
    "font.family": "DejaVu Sans",   # a mesma fonte no Windows e no Linux do GitHub Actions
    "font.size": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#B4BAC4",
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.titlepad": 10,
    "text.color": TINTA,
    "axes.labelcolor": GRAFITE,
    "xtick.color": GRAFITE,
    "ytick.color": GRAFITE,
})


# ---------- formatação no padrão brasileiro ----------

def br(valor: float, casas: int = 1) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def sinal(valor: float, casas: int = 1) -> str:
    return ("+" if valor > 0 else "") + br(valor, casas)


def rotulo_mes(mes: str) -> str:
    ano, numero = mes[:7].split("-")
    return f"{MESES[int(numero) - 1]}/{ano[2:]}"


def data_br(iso: str) -> str:
    ano, mes, dia = iso[:10].split("-")
    return f"{dia}/{mes}/{ano}"


def meses_entre(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


# ---------- 1. consultas ----------

def rodar_consultas() -> dict[str, pd.DataFrame]:
    if not BANCO.exists():
        raise SystemExit("Não achei dados/monitor.sqlite. Rode antes: python atualizar.py")
    con = sqlite3.connect(BANCO)
    # raiz quadrada para a correlação em SQL (nem todo SQLite traz funções matemáticas)
    con.create_function("raiz", 1, lambda v: math.sqrt(v) if v is not None and v > 0 else None,
                        deterministic=True)
    RESULTADOS.mkdir(exist_ok=True)
    resultados = {}
    for arquivo in sorted(SQL.glob("*.sql")):
        texto = arquivo.read_text(encoding="utf-8")
        if arquivo.stem.startswith("00_"):
            con.executescript(texto)          # cria a visão mensal
            continue
        df = pd.read_sql_query(texto, con)
        df.to_csv(RESULTADOS / f"{arquivo.stem}.csv", index=False, encoding="utf-8-sig")
        resultados[arquivo.stem] = df
        if arquivo.stem not in ("02_decisoes_copom", "05_defasagem", "06_serie_mensal"):
            print(f"\n{arquivo.name}\n{df.to_string(index=False)}")
    con.close()
    return resultados


# ---------- 2. números e conclusões ----------

def calcular_numeros(r: dict[str, pd.DataFrame]) -> tuple[dict, list[str]]:
    ult = r["01_ultimos_valores"].set_index("indicador")
    ciclos = r["03_ciclos_selic"]
    resp = r["04_resposta_ciclos_alta"].set_index("ciclo")
    defas = r["05_defasagem"]
    mensal = r["06_serie_mensal"]
    carga = r["07_ultima_carga"]

    altas = ciclos[ciclos["direcao"] == "alta"]
    if altas.empty or resp.empty:
        raise SystemExit("Não há ciclo de alta da Selic com dado de inadimplência para analisar.")
    alta_atual = altas.iloc[-1]
    depois = ciclos[ciclos["ciclo"] > alta_atual["ciclo"]]
    corte = depois.iloc[0] if len(depois) else None
    ra = resp.loc[int(alta_atual["ciclo"])] if int(alta_atual["ciclo"]) in resp.index else resp.iloc[-1]
    anteriores = resp.drop(index=int(ra.name))  # ciclos de alta antes do atual (pode ser vazio)

    inad = mensal.dropna(subset=["inadimplencia"])
    inad_max = inad["inadimplencia"].max()
    inad_ultimo = inad.iloc[-1]
    inad_recorde = bool(inad_ultimo["inadimplencia"] >= inad_max)
    endiv = mensal.dropna(subset=["endividamento"])
    ibc = mensal.dropna(subset=["ibc_br"])
    ibc_pico = ibc.loc[ibc["ibc_br"].idxmax()]

    def melhor(indicador: str, sentido: int) -> pd.Series:
        d = defas[defas["indicador"] == indicador]
        return d.loc[(d["correlacao"] * sentido).idxmax()]

    d_inad = melhor("inadimplencia", 1)
    d_ibc = melhor("ibc_br", -1)
    d_endiv = melhor("endividamento", -1)
    faixa = defas[(defas["indicador"] == "inadimplencia")
                  & (defas["correlacao"] >= d_inad["correlacao"] - 0.05)]["defasagem_meses"]

    executado = carga["executado_em"].iloc[0]
    t = {
        "atualizado_em": data_br(executado),
        "atualizado_iso": executado,
        "execucoes": int(carga["execucoes_registradas"].iloc[0]),
        "linhas_banco": br(int(carga["linhas_no_banco"].sum()), 0),
        "novas_ultima": int(carga["novas"].fillna(0).sum()),
        "revisadas_ultima": int(carga["revisadas"].fillna(0).sum()),
        "futuras_ultima": int(carga["futuras_descartadas"].fillna(0).sum()),
        "status_carga": "ok" if (carga["status"] == "ok").all() else "com falha",
        "inicio_serie": rotulo_mes(mensal["mes"].iloc[0]),
        "inicio_inad": rotulo_mes(inad["mes"].iloc[0]),

        "selic_atual": br(ult.loc["selic", "valor"], 2),
        "selic_mes": rotulo_mes(ult.loc["selic", "ultimo_mes"]),
        "selic_var12": sinal(ult.loc["selic", "variacao_12m_pp"], 2),
        "ibc_atual": br(ult.loc["ibc_br", "valor"], 1),
        "ibc_mes": rotulo_mes(ult.loc["ibc_br", "ultimo_mes"]),
        "ibc_var12": sinal(ult.loc["ibc_br", "variacao_12m_pct"], 1),
        "ibc_pico": br(ibc_pico["ibc_br"], 1),
        "ibc_pico_mes": rotulo_mes(ibc_pico["mes"]),
        "ibc_desde_pico": br(abs(ult.loc["ibc_br", "valor"] / ibc_pico["ibc_br"] - 1) * 100, 1),
        "inad_atual": br(ult.loc["inadimplencia", "valor"], 2),
        "inad_mes": rotulo_mes(ult.loc["inadimplencia", "ultimo_mes"]),
        "inad_var12": sinal(ult.loc["inadimplencia", "variacao_12m_pp"], 2),
        "inad_max": br(inad_max, 2),
        "endiv_atual": br(ult.loc["endividamento", "valor"], 1),
        "endiv_mes": rotulo_mes(ult.loc["endividamento", "ultimo_mes"]),
        "endiv_var12": sinal(ult.loc["endividamento", "variacao_12m_pp"], 1),
        "endiv_max": br(endiv["endividamento"].max(), 1),
        "endiv_max_mes": rotulo_mes(endiv.loc[endiv["endividamento"].idxmax(), "mes"]),

        "alta_inicio": rotulo_mes(alta_atual["primeira_decisao"]),
        "alta_fim": rotulo_mes(alta_atual["ultima_decisao"]),
        "alta_de": br(alta_atual["selic_antes"], 2),
        "alta_para": br(alta_atual["selic_final"], 2),
        "alta_pp": br(alta_atual["variacao_total_pp"], 2),
        "alta_decisoes": int(alta_atual["decisoes"]),
        "corte_inicio": rotulo_mes(corte["primeira_decisao"]) if corte is not None else "",
        "corte_decisoes": int(corte["decisoes"]) if corte is not None else 0,
        "corte_pp": br(abs(corte["variacao_total_pp"]), 2) if corte is not None else "",
        "inad_base_mes": rotulo_mes(ra["mes_base"]),
        "inad_base_iso": ra["mes_base"],
        "inad_base": br(ra["inad_base"], 2),
        "inad_pico_mes": rotulo_mes(ra["mes_pico"]),
        "inad_pico": br(ra["inad_pico"], 2),
        "inad_subiu": br(ra["inad_subiu_pp"], 2),
        "inad_meses": int(ra["meses_ate_pico"]),
        "inad_pico_no_fim": bool(ra["mes_pico"] == ra["ultimo_mes_janela"]),
        "ibc_12m_ciclo": sinal(ra["ibc_var_12m_pct"], 1),
        "endiv_12m_ciclo": sinal(ra["endiv_var_12m_pp"], 1),

        "def_testadas": int(defas[defas["indicador"] == "inadimplencia"]["defasagem_meses"].nunique()),
        "def_max_meses": int(defas["defasagem_meses"].max()),
        "def_inad_k": int(d_inad["defasagem_meses"]),
        "def_inad_r": br(d_inad["correlacao"], 2),
        "def_inad_de": int(faixa.min()),
        "def_inad_ate": int(faixa.max()),
        "def_inad_n": int(d_inad["meses_comparados"]),
        "def_ibc_k": int(d_ibc["defasagem_meses"]),
        "def_ibc_r": br(d_ibc["correlacao"], 2),
        "def_endiv_k": int(d_endiv["defasagem_meses"]),
        "def_endiv_r": br(d_endiv["correlacao"], 2),
    }
    t["frase_recorde"] = (f"o maior nível desde o início da série, em {t['inicio_inad']}" if inad_recorde
                          else f"abaixo do recorde da série, {t['inad_max']}%")

    # frases que mudam conforme os dados
    if ra["inad_subiu_pp"] > 0:
        pico_txt = ("e ainda não tinha parado de subir no último dado" if t["inad_pico_no_fim"]
                    else f"com pico em {t['inad_pico_mes']}")
        t["frase_inad_ciclo"] = (f"A inadimplência subiu {t['inad_subiu']} pontos em {t['inad_meses']} meses, "
                                 f"de {t['inad_base']}% para {t['inad_pico']}%.")
        frase_c2 = (f"passou de {t['inad_base']}% em {t['inad_base_mes']} (mês anterior à primeira alta) para "
                    f"{t['inad_pico']}% em {t['inad_pico_mes']}, {t['inad_subiu']} pontos a mais em {t['inad_meses']} meses, "
                    f"{pico_txt}")
    else:
        t["frase_inad_ciclo"] = f"A inadimplência não passou dos {t['inad_base']}% do mês anterior à primeira alta."
        frase_c2 = (f"não passou dos {t['inad_base']}% de {t['inad_base_mes']} (mês anterior à primeira alta) "
                    f"até {t['inad_mes']}")

    partes, alguma_sem_alta = [], False
    for c in anteriores.iloc[::-1].itertuples():          # do mais recente para o mais antigo
        if c.inad_subiu_pp > 0:
            partes.append(f"no ciclo que começou em {rotulo_mes(c.inicio)} (alta de {br(c.alta_pp, 2)} pontos), a "
                          f"inadimplência foi de {br(c.inad_base, 2)}% para {br(c.inad_pico, 2)}% em {c.meses_ate_pico} meses")
        else:
            alguma_sem_alta = True
            partes.append(f"no de {rotulo_mes(c.inicio)} (alta de {br(c.alta_pp, 2)} pontos), ela não passou dos "
                          f"{br(c.inad_base, 2)}% do início nos 36 meses seguintes")
    if partes:
        frase_ant = "; ".join(partes)
        frase_ant = frase_ant[0].upper() + frase_ant[1:] + "."
        if alguma_sem_alta:
            frase_ant += " Nem toda alta de juros veio acompanhada de alta da inadimplência."
    else:
        frase_ant = "Não há ciclo de alta anterior com dado de inadimplência para comparar."
    t["frase_anteriores"] = frase_ant

    if corte is not None:
        t["frase_corte"] = (f"Os cortes começaram em {t['corte_inicio']}: {t['corte_decisoes']} decisões, somando "
                            f"{t['corte_pp']} ponto a menos, até {t['selic_atual']}% em {t['selic_mes']}.")
        t["selic_contexto"] = f"Chegou a {t['alta_para']}% em {t['alta_fim']}; cortes desde {t['corte_inicio']}."
        n = meses_entre(corte["primeira_decisao"][:7], ult.loc["inadimplencia", "ultimo_mes"][:7])
        t["meses_desde_corte"] = n
        if n < t["def_inad_k"]:
            depois_corte = (f"O último dado de inadimplência ({t['inad_mes']}) é de {n} meses depois do primeiro corte, "
                            f"menos que o atraso de {t['def_inad_k']} meses visto no histórico.")
        else:
            depois_corte = (f"O último dado de inadimplência ({t['inad_mes']}) é de {n} meses depois do primeiro corte; "
                            f"se o padrão histórico se repetir, os próximos dados vão mostrar se a inadimplência "
                            f"acompanha os cortes.")
    else:
        t["frase_corte"] = f"A Selic ainda não começou a cair: está em {t['selic_atual']}% em {t['selic_mes']}."
        t["selic_contexto"] = f"Chegou a {t['alta_para']}% em {t['alta_fim']}; sem cortes desde então."
        depois_corte = "A Selic ainda não começou a cair depois do último ciclo de alta."

    ibc_ult = ult.loc["ibc_br", "valor"]
    ibc_pico_txt = ("no pico da série" if ibc_ult >= ibc_pico["ibc_br"]
                    else f"{t['ibc_desde_pico']}% abaixo do pico de {t['ibc_pico_mes']}")
    endiv_max = endiv["endividamento"].max()
    endiv_txt = ("o maior da série" if ult.loc["endividamento", "valor"] >= endiv_max
                 else f"perto do máximo da série, {t['endiv_max']}% em {t['endiv_max_mes']}")

    conclusoes = [
        f"Ciclo atual: a meta Selic subiu {t['alta_pp']} pontos, de {t['alta_de']}% para {t['alta_para']}% ao ano, "
        f"em {t['alta_decisoes']} decisões do Copom entre {t['alta_inicio']} e {t['alta_fim']}. {t['frase_corte']}",
        f"Inadimplência: nas pessoas físicas, no crédito livre, {frase_c2}. O último dado "
        f"({t['inad_atual']}% em {t['inad_mes']}) é {t['frase_recorde']}.",
        f"Defasagem: foram testadas {t['def_testadas']} defasagens (0 a {t['def_max_meses']} meses) entre a mudança "
        f"de 12 meses da Selic e a mudança de 12 meses da inadimplência depois. A maior correlação foi com "
        f"{t['def_inad_k']} meses ({t['def_inad_r']} em {t['def_inad_n']} meses), e fica perto disso entre "
        f"{t['def_inad_de']} e {t['def_inad_ate']} meses. A conta mede o quanto as duas séries andaram juntas desde "
        f"{t['inicio_inad']}; renda, emprego e regras de crédito também pesam na inadimplência.",
        f"Ciclos anteriores: {frase_ant[0].lower() + frase_ant[1:]}",
        f"Atividade e endividamento: o IBC-Br dessazonalizado estava em {t['ibc_atual']} em {t['ibc_mes']}, "
        f"{t['ibc_var12']}% em 12 meses e {ibc_pico_txt}. A associação com a Selic é mais fraca na atividade "
        f"(correlação de {t['def_ibc_r']} com {t['def_ibc_k']} meses). O endividamento das famílias estava em "
        f"{t['endiv_atual']}% da renda de 12 meses em {t['endiv_mes']} ({t['endiv_var12']} ponto em 12 meses), {endiv_txt}.",
        f"Uso prático: para quem acompanha risco de crédito, o padrão histórico sugere olhar a inadimplência com uns "
        f"{t['def_inad_k']} meses de atraso em relação aos juros. {depois_corte} "
        f"Análise de dados históricos, sem recomendação de investimento.",
    ]
    return t, conclusoes


def estatistica(mensal: pd.DataFrame, defas: pd.DataFrame, k: int) -> dict:
    """Confere a correlação do SQL com o pandas e estima o tamanho do efeito.

    Regressão linear simples (mínimos quadrados): variação de 12 meses da
    inadimplência no mês t + k contra a variação de 12 meses da Selic no mês t.
    Como janelas de 12 meses que se sobrepõem são parecidas entre si, a
    correlação também é refeita só com um mês por ano (amostras sem sobreposição).
    """
    m = mensal.set_index("mes")
    x = m["selic_var_12m_pp"]
    y = m["inadimplencia_var_12m_pp"].shift(-k)
    par = pd.DataFrame({"x": x, "y": y}).dropna()
    r_pandas = par["x"].corr(par["y"])
    r_sql = float(defas[(defas["indicador"] == "inadimplencia") & (defas["defasagem_meses"] == k)]["correlacao"].iloc[0])
    inclinacao = ((par["x"] - par["x"].mean()) * (par["y"] - par["y"].mean())).sum() / ((par["x"] - par["x"].mean()) ** 2).sum()
    intercepto = par["y"].mean() - inclinacao * par["x"].mean()
    r2 = r_pandas ** 2
    anual = [par.iloc[i::12] for i in range(12)]
    r_anuais = [a["x"].corr(a["y"]) for a in anual if len(a) > 3]
    # intervalo de 95% da correlação (transformação de Fisher), usando como tamanho
    # da amostra só os anos sem sobreposição, para não fingir 176 meses independentes
    n_indep = min(len(a) for a in anual)
    z, ep = math.atanh(r_pandas), 1 / math.sqrt(n_indep - 3)
    saida = {
        "defasagem_meses": k, "meses": len(par), "correlacao_pandas": round(r_pandas, 4),
        "correlacao_sql": r_sql, "confere": abs(round(r_pandas, 3) - r_sql) < 0.0015,
        "inclinacao": round(inclinacao, 4), "intercepto": round(intercepto, 4), "r2": round(r2, 4),
        "anos_por_amostra_min": min(len(a) for a in anual), "anos_por_amostra_max": max(len(a) for a in anual),
        "r_anual_min": round(min(r_anuais), 3),
        "r_anual_max": round(max(r_anuais), 3),
        "ic95_n": n_indep,
        "ic95_baixo": round(math.tanh(z - 1.96 * ep), 3),
        "ic95_alto": round(math.tanh(z + 1.96 * ep), 3),
    }
    pd.DataFrame([saida]).to_csv(RESULTADOS / "08_estatistica.csv", index=False, encoding="utf-8-sig")
    print(f"\nEstatística (defasagem de {k} meses)\n{pd.Series(saida).to_string()}")
    if not saida["confere"]:
        raise SystemExit("A correlação do SQL não bate com a do pandas: confira sql/05_defasagem.sql")
    return saida


# ---------- 3. gráficos ----------

def salvar(fig, nome: str) -> None:
    fig.savefig(GRAFICOS / nome, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def faixas_alta(ax, ciclos: pd.DataFrame, inicio: str, fim: str) -> None:
    """Sombreia os ciclos de alta da Selic e fixa o eixo x no período do gráfico."""
    for c in ciclos[ciclos["direcao"] == "alta"].itertuples():
        if c.ultima_decisao[:7] < inicio:
            continue
        ax.axvspan(pd.Timestamp(max(c.primeira_decisao[:7], inicio) + "-01"), pd.Timestamp(c.ultima_decisao[:7] + "-01"),
                   color=FAIXA, zorder=0, linewidth=0)
    ax.set_xlim(pd.Timestamp(inicio + "-01"), pd.Timestamp(fim + "-01") + pd.Timedelta(days=20))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: br(v, 0) if v == int(v) else br(v, 1)))
    anos = int(fim[:4]) - int(inicio[:4])
    ax.xaxis.set_major_locator(mdates.YearLocator(1 if anos <= 8 else 2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def grafico_ciclo_atual(mensal: pd.DataFrame, ciclos: pd.DataFrame, t: dict) -> None:
    df = mensal[mensal["mes"] >= "2022-01"].copy()
    df["data"] = pd.to_datetime(df["mes"] + "-01")
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6.4), sharex=True,
                                 gridspec_kw={"height_ratios": [1, 1.35], "hspace": 0.32})
    for ax in (a1, a2):
        faixas_alta(ax, ciclos, "2022-01", df["mes"].iloc[-1])
        ax.grid(axis="y", color="#E6E9ED")
        ax.set_axisbelow(True)
    a1.step(df["data"], df["selic"], where="post", color=TINTA, linewidth=2)
    a1.set_ylim(0, df["selic"].max() * 1.25)
    a1.set_title("Meta Selic (% ao ano)", fontsize=11.5)
    i = df.dropna(subset=["inadimplencia"])
    a2.plot(i["data"], i["inadimplencia"], color=COBALTO, linewidth=2.2)
    a2.scatter(i["data"].iloc[-1], i["inadimplencia"].iloc[-1], s=60, color=MARCA, edgecolor=TINTA, zorder=3)
    a2.annotate(f"{t['inad_atual']}% em {t['inad_mes']}", (i["data"].iloc[-1], i["inadimplencia"].iloc[-1]),
                xytext=(-10, 10), textcoords="offset points", ha="right", fontsize=10.5, fontweight="bold")
    base = i[i["mes"] == t["inad_base_iso"]]
    if len(base):
        a2.scatter(base["data"], base["inadimplencia"], s=40, color=TINTA, zorder=3)
        a2.annotate(f"{t['inad_base']}% em {t['inad_base_mes']}", (base["data"].iloc[0], base["inadimplencia"].iloc[0]),
                    xytext=(0, -18), textcoords="offset points", ha="center", fontsize=10)
    a2.set_ylim(i["inadimplencia"].min() * 0.85, i["inadimplencia"].max() * 1.1)
    a2.set_title("Inadimplência das pessoas físicas, crédito livre (% da carteira)", fontsize=11.5)
    a1.text(pd.Timestamp(t_iso(t["alta_inicio"])), a1.get_ylim()[1] * 0.93, "  ciclo de alta", fontsize=9.5,
            color=GRAFITE, va="top")
    fig.suptitle(f"A Selic subiu {t['alta_pp']} pontos; veja o que a inadimplência fez depois",
                 x=0.125, ha="left", fontsize=14, fontweight="bold", y=0.99)
    salvar(fig, "ciclo_atual.png")


def t_iso(rotulo: str) -> str:
    """'set/24' -> '2024-09-01'."""
    mes, ano = rotulo.split("/")
    return f"20{ano}-{MESES.index(mes) + 1:02d}-01"


def grafico_historico(mensal: pd.DataFrame, ciclos: pd.DataFrame) -> None:
    df = mensal[mensal["mes"] >= "2011-01"].copy()
    df["data"] = pd.to_datetime(df["mes"] + "-01")
    series = [("selic", "Meta Selic (% ao ano)", TINTA, True),
              ("ibc_br", "IBC-Br com ajuste sazonal (índice)", COBALTO, False),
              ("inadimplencia", "Inadimplência PF, crédito livre (%)", COBALTO, False),
              ("endividamento", "Endividamento das famílias (% da renda de 12 meses)", COBALTO, False)]
    fig, eixos = plt.subplots(4, 1, figsize=(10, 9), sharex=True, gridspec_kw={"hspace": 0.45})
    for ax, (col, titulo, cor, degrau) in zip(eixos, series):
        faixas_alta(ax, ciclos, "2011-01", df["mes"].iloc[-1])
        d = df.dropna(subset=[col])
        if degrau:
            ax.step(d["data"], d[col], where="post", color=cor, linewidth=1.8)
        else:
            ax.plot(d["data"], d[col], color=cor, linewidth=1.8)
        ax.set_title(titulo, fontsize=11)
        ax.grid(axis="y", color="#E6E9ED")
        ax.set_axisbelow(True)
    fig.suptitle("Juros, atividade, inadimplência e endividamento desde 2011\n(faixas sombreadas: ciclos de alta da Selic)",
                 x=0.125, ha="left", fontsize=13, fontweight="bold", y=0.995)
    salvar(fig, "historico.png")


def grafico_defasagem(defas: pd.DataFrame, t: dict) -> None:
    d = defas[defas["indicador"] == "inadimplencia"]
    fig, ax = plt.subplots(figsize=(10, 4.2))
    cores = [MARCA if k == t["def_inad_k"] else (COBALTO if r > 0 else CINZA)
             for k, r in zip(d["defasagem_meses"], d["correlacao"])]
    ax.bar(d["defasagem_meses"], d["correlacao"], color=cores, width=0.72,
           edgecolor=[TINTA if k == t["def_inad_k"] else "none" for k in d["defasagem_meses"]])
    ax.axhline(0, color=TINTA, linewidth=0.8)
    ax.annotate(f"{t['def_inad_k']} meses: {t['def_inad_r']}", (t["def_inad_k"], d["correlacao"].max()),
                xytext=(0, 6), textcoords="offset points", ha="center", fontsize=10, fontweight="bold")
    ax.set_xticks(range(0, 25, 3))
    ax.set_xlabel("Meses depois da mudança da Selic")
    ax.set_ylabel("Correlação")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: br(v, 1)))
    ax.set_ylim(-0.45, 0.85)
    ax.grid(axis="y", color="#E6E9ED")
    ax.set_axisbelow(True)
    ax.set_title("Com quantos meses de atraso a inadimplência anda junto com a Selic\n"
                 "(correlação entre a variação de 12 meses da Selic e a da inadimplência k meses depois)")
    salvar(fig, "defasagem.png")


def trajetorias(mensal: pd.DataFrame, resp: pd.DataFrame) -> list[dict]:
    """Variação da inadimplência (pontos) desde o mês base de cada ciclo de alta, de 0 a 36 meses."""
    saida = []
    m = mensal.set_index("mes")["inadimplencia"]
    for c in resp.itertuples():
        pontos = []
        for k in range(0, 37):
            ano = int(c.mes_base[:4]) + (int(c.mes_base[5:7]) - 1 + k) // 12
            mes = (int(c.mes_base[5:7]) - 1 + k) % 12 + 1
            chave = f"{ano}-{mes:02d}"
            if chave in m.index and pd.notna(m[chave]):
                pontos.append({"k": k, "mes": chave, "valor": round(float(m[chave]), 2),
                               "dif": round(float(m[chave] - c.inad_base), 2)})
        saida.append({"ciclo": int(c.ciclo), "inicio": c.inicio, "alta_pp": float(c.alta_pp), "pontos": pontos})
    return saida


def grafico_ciclos(traj: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.6))
    estilos = [(CINZA, 1.6), (GRAFITE, 1.8), (COBALTO, 2.6)]
    ultimos = traj[-3:]
    for (cor, larg), c in zip(estilos[-len(ultimos):], ultimos):
        k = [p["k"] for p in c["pontos"]]
        v = [p["dif"] for p in c["pontos"]]
        ax.plot(k, v, color=cor, linewidth=larg)
        ax.annotate(f"alta de {rotulo_mes(c['inicio'])} (+{br(c['alta_pp'], 2)} p.p. na Selic)", (k[-1], v[-1]),
                    xytext=(6, 0), textcoords="offset points", va="center", fontsize=9.5, color=cor)
    ax.axhline(0, color=TINTA, linewidth=0.8)
    ax.set_xlim(0, 52)
    ax.set_xticks(range(0, 37, 6))
    ax.set_xlabel("Meses depois do mês anterior à primeira alta")
    ax.set_ylabel("Pontos percentuais")
    ax.grid(axis="y", color="#E6E9ED")
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: br(v, 1)))
    ax.set_title("Quanto a inadimplência PF (crédito livre) mudou depois de cada ciclo de alta")
    salvar(fig, "ciclos_alta.png")


def imagem_linkedin(mensal: pd.DataFrame, ciclos: pd.DataFrame, t: dict) -> None:
    """Imagem do post: 1080 x 1350 px, número grande + o gráfico que prova."""
    df = mensal[mensal["mes"] >= "2022-01"].copy()
    df["data"] = pd.to_datetime(df["mes"] + "-01")
    fig = plt.figure(figsize=(10.8, 13.5), dpi=100, facecolor=PAPEL)
    fig.text(0.07, 0.935, "Juros e inadimplência das famílias", fontsize=26, fontweight="bold", color=GRAFITE)
    fig.text(0.07, 0.80, f"{t['inad_atual']}%", fontsize=120, fontweight="bold", color=TINTA)
    fig.text(0.07, 0.758, f"da carteira de crédito livre das pessoas físicas está em atraso ({t['inad_mes']}):",
             fontsize=20, color=TINTA)
    fig.text(0.07, 0.732, f"{t['frase_recorde']}.", fontsize=20, color=TINTA)
    fig.text(0.07, 0.706, f"Antes da Selic subir, era {t['inad_base']}%.", fontsize=20, color=TINTA, fontweight="bold")
    a1 = fig.add_axes([0.1, 0.46, 0.83, 0.18], facecolor=PAPEL)
    a2 = fig.add_axes([0.1, 0.13, 0.83, 0.28], facecolor=PAPEL, sharex=a1)
    for ax in (a1, a2):
        faixas_alta(ax, ciclos, "2022-01", df["mes"].iloc[-1])
        ax.grid(axis="y", color="#D5DAD2")
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=15)
    a1.step(df["data"], df["selic"], where="post", color=TINTA, linewidth=3)
    a1.set_ylim(0, df["selic"].max() * 1.25)
    a1.set_title(f"Meta Selic (% ao ano): +{t['alta_pp']} pontos entre {t['alta_inicio']} e {t['alta_fim']}",
                 fontsize=18, loc="left")
    i = df.dropna(subset=["inadimplencia"])
    a2.plot(i["data"], i["inadimplencia"], color=COBALTO, linewidth=3.5)
    a2.scatter(i["data"].iloc[-1], i["inadimplencia"].iloc[-1], s=220, color=MARCA, edgecolor=TINTA,
               linewidth=2, zorder=3)
    a2.set_title("Inadimplência PF, crédito livre (%)", fontsize=18, loc="left")
    plt.setp(a1.get_xticklabels(), visible=False)
    fig.text(0.07, 0.045, f"Luan Carvalho · github.com/CarvalhoO3/{SLUG}", fontsize=18, color=TINTA,
             fontweight="bold")
    fig.text(0.07, 0.02, f"Dados: Banco Central do Brasil, SGS (ODbL). Faixa sombreada: ciclos de alta. "
             f"Atualizado em {t['atualizado_em']}.", fontsize=13, color=GRAFITE)
    fig.savefig(PASTA / "linkedin-imagem.png", dpi=100, facecolor=PAPEL)
    plt.close(fig)


# ---------- 4. painel ----------

def gerar_painel(t: dict, conclusoes: list[str], r: dict[str, pd.DataFrame], traj: list[dict]) -> None:
    def registros(df: pd.DataFrame) -> list[dict]:
        return json.loads(df.to_json(orient="records", force_ascii=False))

    dados = {
        "mensal": [[m.mes, m.selic, m.ibc_br, m.inadimplencia, m.endividamento]
                   for m in r["06_serie_mensal"].astype(object).where(r["06_serie_mensal"].notna(), None).itertuples()],
        "ultimos": registros(r["01_ultimos_valores"]),
        "ciclos": registros(r["03_ciclos_selic"]),
        "resposta": registros(r["04_resposta_ciclos_alta"]),
        "trajetorias": traj,
        "defasagem": registros(r["05_defasagem"]),
        "carga": registros(r["07_ultima_carga"]),
        "decisoes": registros(r["02_decisoes_copom"]),
    }
    valores = {chave: html.escape(str(valor)) for chave, valor in t.items()}
    for n, c in enumerate(conclusoes, start=1):
        valores[f"achado{n}"] = html.escape(c)
    valores["slug"] = SLUG
    resp = r["04_resposta_ciclos_alta"]
    ultimo = resp["ciclo"].iloc[-1]
    linhas = []
    for c in resp.itertuples():
        classe = ' class="atual"' if c.ciclo == ultimo else ""
        linhas.append(
            f"<tr{classe}><td>{rotulo_mes(c.inicio)}</td><td class=\"num\">+{br(c.alta_pp, 2)}</td>"
            f"<td class=\"num\">{br(c.inad_base, 2)}</td><td class=\"num\">{br(c.inad_pico, 2)}</td>"
            f"<td class=\"num\">{sinal(c.inad_subiu_pp, 2)}</td><td class=\"num\">{c.meses_ate_pico}</td>"
            f"<td class=\"num\">{sinal(c.ibc_var_12m_pct, 1)}</td></tr>")
    valores["tabela_ciclos"] = "\n".join(linhas)
    linhas = []
    for c in r["07_ultima_carga"].itertuples():
        linhas.append(
            f"<tr><td>{CURTOS[c.codigo]} ({c.codigo})</td><td>{'ok' if c.status == 'ok' else 'falhou'}</td>"
            f"<td class=\"num\">{br(c.recebidas or 0, 0)}</td><td class=\"num\">{br(c.novas or 0, 0)}</td>"
            f"<td class=\"num\">{br(c.revisadas or 0, 0)}</td><td class=\"num\">{rotulo_mes(c.ultima_data)}</td>"
            f"<td class=\"num\">{br(c.linhas_no_banco, 0)}</td></tr>")
    valores["tabela_carga"] = "\n".join(linhas)
    valores["dados_json"] = (json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
                             .replace("</", "<\\/").replace("<!--", "<\\!--")
                             .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    modelo = Template((PASTA / "painel_modelo.html").read_text(encoding="utf-8"))
    (PASTA / "painel.html").write_text(modelo.substitute(valores), encoding="utf-8")


def main() -> None:
    GRAFICOS.mkdir(exist_ok=True)
    r = rodar_consultas()
    t, conclusoes = calcular_numeros(r)
    traj = trajetorias(r["06_serie_mensal"], r["04_resposta_ciclos_alta"])
    est = estatistica(r["06_serie_mensal"], r["05_defasagem"], t["def_inad_k"])
    t["reg_inclinacao"] = br(est["inclinacao"], 2)
    t["reg_r2"] = br(est["r2"] * 100, 0)
    t["reg_meses"] = est["meses"]
    t["r_anual_min"] = br(est["r_anual_min"], 2)
    t["r_anual_max"] = br(est["r_anual_max"], 2)
    t["anos_min"] = est["anos_por_amostra_min"]
    t["anos_max"] = est["anos_por_amostra_max"]
    t["ic95_baixo"] = br(est["ic95_baixo"], 2)
    t["ic95_alto"] = br(est["ic95_alto"], 2)
    t["ic95_n"] = est["ic95_n"]
    conclusoes[2] += (f" Numa regressão simples, cada 1 ponto a mais de alta da Selic em 12 meses vem junto com "
                      f"{t['reg_inclinacao']} ponto a mais de inadimplência {t['def_inad_k']} meses depois (R² de "
                      f"{t['reg_r2']}%). Refeita só com um mês por ano, para não contar a "
                      f"mesma janela duas vezes, a correlação fica entre {t['r_anual_min']} e {t['r_anual_max']}. "
                      f"Contando só {t['ic95_n']} anos independentes, o intervalo de 95% da correlação vai de "
                      f"{t['ic95_baixo']} a {t['ic95_alto']}: largo, mas sempre positivo.")

    grafico_ciclo_atual(r["06_serie_mensal"], r["03_ciclos_selic"], t)
    grafico_historico(r["06_serie_mensal"], r["03_ciclos_selic"])
    grafico_defasagem(r["05_defasagem"], t)
    grafico_ciclos(traj)

    destaques = [
        {"numero": f"{t['inad_atual']}%",
         "texto": f"da carteira de crédito livre das famílias em atraso em {t['inad_mes']}"},
        {"numero": f"+{t['alta_pp']} p.p.",
         "texto": f"de alta da Selic entre {t['alta_inicio']} e {t['alta_fim']}"},
        {"numero": f"{t['def_inad_k']} meses",
         "texto": "de atraso com a maior correlação entre Selic e inadimplência"},
    ]
    (RESULTADOS / "numeros.json").write_text(
        json.dumps({"texto": t, "destaques": destaques, "conclusoes": conclusoes}, ensure_ascii=False, indent=2), encoding="utf-8")
    lista = "\n".join(f"{i}. {c}" for i, c in enumerate(conclusoes, start=1))
    (RESULTADOS / "conclusoes.md").write_text(lista + "\n", encoding="utf-8")
    readme = PASTA / "README.md"
    if readme.exists():  # troca só o trecho entre as marcas, para o README seguir os dados
        texto = readme.read_text(encoding="utf-8")
        ini, fim = "<!-- CONCLUSOES:INICIO -->", "<!-- CONCLUSOES:FIM -->"
        if ini in texto and fim in texto:
            antes, resto = texto.split(ini, 1)
            readme.write_text(f"{antes}{ini}\n{lista}\n{fim}{resto.split(fim, 1)[1]}", encoding="utf-8")
    gerar_painel(t, conclusoes, r, traj)
    imagem_linkedin(r["06_serie_mensal"], r["03_ciclos_selic"], t)

    print("\nConclusões")
    for i, c in enumerate(conclusoes, start=1):
        print(f"  {i}. {c}")
    print("\nPronto: resultados/, graficos/, painel.html e linkedin-imagem.png atualizados.")


if __name__ == "__main__":
    main()
