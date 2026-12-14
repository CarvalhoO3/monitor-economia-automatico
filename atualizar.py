"""
Monitor da economia: baixa as séries do Banco Central (API SGS), confere e grava.

O que faz:
1. Para cada série, vê no banco (dados/monitor.sqlite) até que data já tem dados
   e baixa só a parte nova, mais uma janela de revisão (o BCB revisa os últimos
   meses; o IBC-Br dessazonalizado é revisto inteiro a cada divulgação).
2. Cada pedido tem tempo limite e é repetido até 4 vezes, com espera crescente.
3. Confere o que chegou: data válida, valor numérico, data repetida, data no
   futuro, buraco na sequência mensal, valor fora da faixa esperada e salto
   grande de um mês para o outro.
4. Se a série passar, grava com "upsert" (insere o novo e atualiza o revisado)
   numa transação. Se falhar, nada daquela série é gravado e o script termina
   com código 1, para a automação não publicar dado ruim.
5. Registra cada execução na tabela cargas (linhas novas, revisadas, alertas).

Como rodar:  python atualizar.py            (incremental)
             python atualizar.py --completo (baixa tudo de novo)
"""
import argparse
import datetime as dt
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import requests

sys.stdout.reconfigure(encoding="utf-8")

PASTA = Path(__file__).resolve().parent
BANCO = PASTA / "dados" / "monitor.sqlite"
URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
INICIO = dt.date(2003, 1, 1)   # início do IBC-Br; as outras séries começam depois
TIMEOUT = 30                   # segundos por pedido
TENTATIVAS = 4
ANOS_POR_PEDIDO = 9            # a API recusa séries diárias com mais de 10 anos por pedido


@dataclass(frozen=True)
class Serie:
    codigo: int
    nome: str
    unidade: str
    periodicidade: str        # "diaria" ou "mensal"
    minimo: float             # faixa esperada: fora dela a carga falha
    maximo: float
    salto_alerta: float       # variação de um mês para o outro que gera alerta
    revisao_meses: int | None  # meses rebaixados a cada carga; None = série inteira


SERIES = (
    Serie(432, "Meta Selic definida pelo Copom", "% ao ano", "diaria", 0.5, 50, 3.0, 2),
    Serie(24364, "IBC-Br com ajuste sazonal", "índice (2002 = 100)", "mensal", 50, 200, 12.0, None),
    Serie(21112, "Inadimplência das pessoas físicas, crédito livre", "% da carteira", "mensal",
          0, 30, 1.5, 24),
    Serie(29037, "Endividamento das famílias com o SFN (RNDBF)", "% da renda de 12 meses", "mensal",
          0, 100, 2.0, 24),
)


class FalhaValidacao(Exception):
    pass


# ---------- banco ----------

def abrir_banco() -> sqlite3.Connection:
    BANCO.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(BANCO)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS series (
            codigo INTEGER PRIMARY KEY, nome TEXT NOT NULL, unidade TEXT NOT NULL,
            periodicidade TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS observacoes (
            codigo INTEGER NOT NULL REFERENCES series(codigo),
            data TEXT NOT NULL,              -- AAAA-MM-DD
            valor REAL NOT NULL,
            carregado_em TEXT NOT NULL,      -- quando entrou ou mudou pela última vez
            PRIMARY KEY (codigo, data));
        CREATE TABLE IF NOT EXISTS cargas (
            executado_em TEXT NOT NULL, codigo INTEGER NOT NULL, status TEXT NOT NULL,
            pedido_desde TEXT, recebidas INTEGER, novas INTEGER, revisadas INTEGER,
            futuras_descartadas INTEGER, alertas TEXT, ultima_data TEXT);
    """)
    for s in SERIES:
        con.execute("INSERT OR REPLACE INTO series VALUES (?, ?, ?, ?)",
                    (s.codigo, s.nome, s.unidade, s.periodicidade))
    con.commit()
    return con


def ultima_data(con: sqlite3.Connection, codigo: int) -> dt.date | None:
    valor = con.execute("SELECT MAX(data) FROM observacoes WHERE codigo = ?", (codigo,)).fetchone()[0]
    return dt.date.fromisoformat(valor) if valor else None


def desde_quando(serie: Serie, ultima: dt.date | None, completo: bool) -> dt.date:
    if completo or ultima is None or serie.revisao_meses is None:
        return INICIO
    mes = ultima.month - serie.revisao_meses
    ano = ultima.year + (mes - 1) // 12
    return max(INICIO, dt.date(ano, (mes - 1) % 12 + 1, 1))


# ---------- download ----------

def baixar_trecho(codigo: int, inicio: dt.date, fim: dt.date) -> list[dict]:
    params = {"formato": "json", "dataInicial": inicio.strftime("%d/%m/%Y"),
              "dataFinal": fim.strftime("%d/%m/%Y")}
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            r = requests.get(URL.format(codigo=codigo), params=params, timeout=TIMEOUT,
                             headers={"Accept": "application/json"})
            if r.status_code == 404:      # trecho sem nenhum dado
                return []
            r.raise_for_status()
            dados = r.json()
            if not isinstance(dados, list):
                raise ValueError(f"resposta inesperada: {str(dados)[:120]}")
            return dados
        except (requests.RequestException, ValueError) as erro:
            if tentativa == TENTATIVAS:
                raise
            espera = 2 ** tentativa
            print(f"    tentativa {tentativa} falhou ({erro}); nova tentativa em {espera} s")
            time.sleep(espera)
    return []


def baixar(serie: Serie, desde: dt.date, hoje: dt.date) -> list[dict]:
    """Pede em blocos de até 9 anos (limite da API para séries diárias)."""
    registros, inicio = [], desde
    while inicio <= hoje:
        fim = min(dt.date(inicio.year + ANOS_POR_PEDIDO, 12, 31), hoje + dt.timedelta(days=60))
        registros += baixar_trecho(serie.codigo, inicio, fim)
        inicio = fim + dt.timedelta(days=1)
    return registros


# ---------- validação ----------

def validar(serie: Serie, brutos: list[dict], hoje: dt.date) -> tuple[list[tuple[str, float]], int, list[str]]:
    """Devolve (linhas válidas, datas futuras descartadas, alertas).
    Levanta FalhaValidacao quando o dado não pode ser gravado."""
    erros, alertas, linhas, futuras = [], [], {}, 0
    for item in brutos:
        texto_data, texto_valor = item.get("data"), item.get("valor")
        try:
            data = dt.datetime.strptime(texto_data, "%d/%m/%Y").date()
        except (TypeError, ValueError):
            erros.append(f"data inválida: {texto_data!r}")
            continue
        if texto_valor in (None, ""):
            erros.append(f"valor vazio em {data}")
            continue
        try:
            valor = float(texto_valor)
        except ValueError:
            erros.append(f"valor não numérico em {data}: {texto_valor!r}")
            continue
        if data > hoje:
            # a meta Selic já vem preenchida até a próxima reunião do Copom
            futuras += 1
            continue
        if serie.periodicidade == "mensal" and data.day != 1:
            erros.append(f"série mensal com data fora do dia 1: {data}")
        if not serie.minimo <= valor <= serie.maximo:
            erros.append(f"valor fora da faixa {serie.minimo} a {serie.maximo} em {data}: {valor}")
        chave = data.isoformat()
        if chave in linhas and linhas[chave] != valor:
            erros.append(f"data repetida com valores diferentes: {data}")
        linhas[chave] = valor

    ordenadas = sorted(linhas.items())
    if serie.periodicidade == "mensal":
        for (a, va), (b, vb) in zip(ordenadas, ordenadas[1:]):
            da, db = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
            if (db.year - da.year) * 12 + db.month - da.month != 1:
                erros.append(f"buraco na sequência mensal entre {a} e {b}")
            salto = abs(vb - va) / abs(va) * 100 if serie.unidade.startswith("índice") else abs(vb - va)
            if salto > serie.salto_alerta:
                alertas.append(f"salto de {salto:.1f} em {b}")
    if not ordenadas:
        erros.append("nenhuma linha válida recebida")
    if erros:
        raise FalhaValidacao("; ".join(erros[:5]) + (f" (+{len(erros) - 5})" if len(erros) > 5 else ""))
    return ordenadas, futuras, alertas


# ---------- gravação ----------

def gravar(con: sqlite3.Connection, codigo: int, linhas: list[tuple[str, float]], agora: str) -> tuple[int, int]:
    antes = dict(con.execute("SELECT data, valor FROM observacoes WHERE codigo = ? AND data >= ?",
                             (codigo, linhas[0][0])).fetchall())
    novas = sum(1 for d, _ in linhas if d not in antes)
    revisadas = sum(1 for d, v in linhas if d in antes and abs(antes[d] - v) > 1e-9)
    con.executemany("""
        INSERT INTO observacoes (codigo, data, valor, carregado_em) VALUES (?, ?, ?, ?)
        ON CONFLICT (codigo, data) DO UPDATE SET valor = excluded.valor, carregado_em = excluded.carregado_em
        WHERE observacoes.valor <> excluded.valor
    """, [(codigo, d, v, agora) for d, v in linhas])
    return novas, revisadas


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--completo", action="store_true", help="baixa todas as séries desde o início")
    args = parser.parse_args()

    hoje = dt.date.today()
    agora = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    con = abrir_banco()
    falhas = 0
    print(f"Atualização de {hoje.isoformat()} ({'completa' if args.completo else 'incremental'})")
    for s in SERIES:
        desde = desde_quando(s, ultima_data(con, s.codigo), args.completo)
        print(f"  {s.codigo} {s.nome}: pedindo desde {desde.isoformat()}")
        registro = {"pedido_desde": desde.isoformat(), "recebidas": None, "novas": None,
                    "revisadas": None, "futuras": None, "alertas": "", "status": "ok"}
        try:
            brutos = baixar(s, desde, hoje)
            linhas, futuras, alertas = validar(s, brutos, hoje)
            with con:  # transação: grava tudo da série ou nada
                novas, revisadas = gravar(con, s.codigo, linhas, agora)
            registro.update(recebidas=len(brutos), novas=novas, revisadas=revisadas,
                            futuras=futuras, alertas=" | ".join(alertas))
            print(f"    {len(brutos)} recebidas, {novas} novas, {revisadas} revisadas, "
                  f"{futuras} datas futuras descartadas, {len(alertas)} alertas")
            for a in alertas:
                print(f"    alerta: {a}")
        except (FalhaValidacao, requests.RequestException, ValueError) as erro:
            falhas += 1
            registro.update(status="falhou", alertas=str(erro)[:500])
            print(f"    FALHOU: {erro}")
        with con:
            con.execute("INSERT INTO cargas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (agora, s.codigo, registro["status"], registro["pedido_desde"],
                         registro["recebidas"], registro["novas"], registro["revisadas"],
                         registro["futuras"], registro["alertas"], ultima_data(con, s.codigo).isoformat()
                         if ultima_data(con, s.codigo) else None))
    con.close()
    if falhas:
        print(f"{falhas} série(s) com falha: nada delas foi gravado.")
        return 1
    print("Pronto: dados/monitor.sqlite atualizado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
