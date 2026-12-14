"""Parte 2: modelo exponencial com migração.

    dP/dt = r·P + M   ->   P(t) = (P0 + M/r)·e^(r·(t − t0)) − M/r

r = taxa de crescimento NATURAL (nascimentos − óbitos), M = migração líquida
(hab/ano, constante).

Por que em duas etapas: com apenas censos, r e M não são identificáveis
(curvas com combinações muito diferentes de r e M passam quase igualmente
bem pelos pontos) e o ajuste livre chega a dar r negativo, sem sentido
físico. Por isso r vem das estatísticas vitais e M é o resíduo.

Ponderação: aqui NÃO há ajuste por mínimos quadrados. O modelo é calibrado
para passar EXATAMENTE pelos dois últimos censos (P0 = censo 1 e M escolhido
para acertar o censo 2). Isso equivale a dar peso total (infinito) aos dois
censos e peso zero a todo o resto (estimativas, censos anteriores).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from dados import ano_decimal


@dataclass
class ModeloMigracao:
    """P(t) = (P0 + M/r)·e^(r·(t − t0)) − M/r."""

    P0: float
    r: float
    M: float
    t0: float

    def populacao(self, t):
        """População prevista no(s) instante(s) ``t`` (ano decimal)."""
        dt = np.asarray(t, dtype=float) - self.t0
        k = self.M / self.r
        return (self.P0 + k) * np.exp(self.r * dt) - k


def ultimos_censos(pop: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Os dois últimos censos (a contagem de 2007 não entra)."""
    censos = pop[pop["fonte"] == "censo"].sort_values("t_decimal")
    if len(censos) < 2:
        raise ValueError("São necessários pelo menos dois censos.")
    return censos.iloc[-2], censos.iloc[-1]


def eventos_no_intervalo(vitais: pd.DataFrame, ano1: int, ano2: int) -> pd.DataFrame:
    """Nascimentos e óbitos de ano1+1 até ano2 (ex.: 2011–2022 para 2010–2022)."""
    anos = range(ano1 + 1, ano2 + 1)
    trecho = vitais[vitais["ano"].isin(anos)].dropna()
    faltando = sorted(set(anos) - set(trecho["ano"]))
    if faltando:
        raise ValueError(
            f"Faltam nascimentos/óbitos para os anos {faltando} "
            f"(as tabelas 2609/2654 começam em 2003)."
        )
    return trecho


def taxa_natural(nascimentos: float, obitos: float, P1: float, P2: float, dt: float) -> float:
    """r = (N − O) / Δt / P_média, com P_média = média geométrica dos censos."""
    p_media = np.sqrt(P1 * P2)
    return (nascimentos - obitos) / dt / p_media


def migracao_liquida(P1: float, P2: float, r: float, dt: float) -> float:
    """M que faz o modelo passar exatamente pelos dois censos:

        M = (P2 − P1·e^(r·Δt))·r / (e^(r·Δt) − 1)
    """
    e = np.exp(r * dt)
    return (P2 - P1 * e) * r / (e - 1)


@dataclass
class Calibracao:
    """Resultado da calibração da Parte 2."""

    modelo: ModeloMigracao
    censo1: pd.Series
    censo2: pd.Series
    nascimentos: float
    obitos: float
    dt: float
    balanco: pd.DataFrame


def calibrar(pop: pd.DataFrame, vitais: pd.DataFrame) -> Calibracao:
    """Etapa 1: r natural pelas estatísticas vitais; etapa 2: M pelos censos."""
    c1, c2 = ultimos_censos(pop)
    dt = c2["t_decimal"] - c1["t_decimal"]
    trecho = eventos_no_intervalo(vitais, int(c1["ano"]), int(c2["ano"]))
    N, O = trecho["nascimentos"].sum(), trecho["obitos"].sum()

    r = taxa_natural(N, O, c1["pop"], c2["pop"], dt)
    M = migracao_liquida(c1["pop"], c2["pop"], r, dt)
    modelo = ModeloMigracao(P0=float(c1["pop"]), r=float(r), M=float(M),
                            t0=float(c1["t_decimal"]))
    return Calibracao(modelo, c1, c2, float(N), float(O), float(dt),
                      balanco_demografico(c1["pop"], c2["pop"], N, O))


def balanco_demografico(P1: float, P2: float, N: float, O: float) -> pd.DataFrame:
    """Crescimento total = natural (N − O) + migração líquida (resíduo)."""
    total = P2 - P1
    natural = N - O
    migracao = total - natural
    return pd.DataFrame({
        "componente": ["Crescimento total", "Crescimento natural (N − O)",
                       "Migração líquida (resíduo)"],
        "habitantes": [total, natural, migracao],
        "percentual": [100.0, 100 * natural / total, 100 * migracao / total],
    })


def taxas_brutas(vitais: pd.DataFrame, pop: pd.DataFrame) -> pd.DataFrame:
    """Taxas brutas de natalidade (TBN) e mortalidade (TBM), por mil hab.

    O denominador é a estimativa anual do IBGE. Nos anos sem estimativa
    (anos de censo/contagem e lacunas como 2023) usa-se a interpolação
    log-linear da série de população em 01/07 daquele ano.
    """
    estimativas = pop[pop["fonte"] == "estimativa"].set_index("ano")["pop"]
    serie = pop.sort_values("t_decimal")
    linhas = []
    for _, v in vitais.dropna().iterrows():
        ano = int(v["ano"])
        if ano in estimativas.index:
            denom, origem = estimativas[ano], "estimativa"
        else:
            t = ano_decimal(date(ano, 7, 1))
            denom = float(np.exp(np.interp(t, serie["t_decimal"], np.log(serie["pop"]))))
            origem = "interpolado"
        linhas.append({
            "ano": ano, "nascimentos": int(v["nascimentos"]), "obitos": int(v["obitos"]),
            "populacao": round(denom), "denominador": origem,
            "TBN": 1000 * v["nascimentos"] / denom, "TBM": 1000 * v["obitos"] / denom,
        })
    return pd.DataFrame(linhas)
