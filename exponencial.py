"""Parte 1: modelo exponencial simples.

    dP/dt = r·P   ->   P(t) = P0·e^(r·(t − t0))

O ajuste é feito por mínimos quadrados ponderados na forma linearizada
    ln P = ln P0 + r·(t − t0)
minimizando S = Σ wᵢ·(ln Pᵢ − a − r·tᵢ)², com tᵢ = t_decimal − t0.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

CENSOS = ("censo", "contagem")


@dataclass
class ModeloExponencial:
    """P(t) = P0·e^(r·(t − t0)), com t em anos decimais."""

    P0: float
    r: float
    t0: float

    def populacao(self, t):
        """População prevista no(s) instante(s) ``t`` (ano decimal)."""
        return self.P0 * np.exp(self.r * (np.asarray(t, dtype=float) - self.t0))


# ---------------------------------------------------------------------------
# Ajuste
# ---------------------------------------------------------------------------

def ajuste_ponderado(t, y, w) -> tuple[float, float]:
    """Mínimos quadrados ponderados de y = a + r·t pelas fórmulas fechadas.

        t̄ = Σw·t / Σw ;  ȳ = Σw·y / Σw
        r = Σw(t − t̄)(y − ȳ) / Σw(t − t̄)²
        a = ȳ − r·t̄

    Retorna (a, r).
    """
    t, y, w = (np.asarray(v, dtype=float) for v in (t, y, w))
    t_med = np.sum(w * t) / np.sum(w)
    y_med = np.sum(w * y) / np.sum(w)
    r = np.sum(w * (t - t_med) * (y - y_med)) / np.sum(w * (t - t_med) ** 2)
    a = y_med - r * t_med
    return a, r


def ajuste_polyfit(t, y, w) -> tuple[float, float]:
    """Mesmo ajuste via ``np.polyfit``, para conferência.

    ATENÇÃO: o polyfit multiplica o RESÍDUO pelo peso (minimiza Σ(wᵢ·eᵢ)²),
    e não o resíduo ao quadrado; por isso passamos w = sqrt(peso).
    """
    r, a = np.polyfit(t, y, 1, w=np.sqrt(np.asarray(w, dtype=float)))
    return a, r


def conjunto_ajuste(
    pop: pd.DataFrame, anos: tuple[int, int], peso_censo: float, peso_estimativa: float
) -> pd.DataFrame:
    """Pontos da janela ``anos`` com o peso de cada fonte.

    Censos e contagem recebem ``peso_censo``; estimativas, ``peso_estimativa``.
    Pontos com peso 0 são descartados (com peso_estimativa = 0 ficam só os
    censos e a contagem).
    """
    janela = pop[(pop["ano"] >= anos[0]) & (pop["ano"] <= anos[1])].copy()
    janela["peso"] = np.where(janela["fonte"].isin(CENSOS), peso_censo, peso_estimativa)
    return janela[janela["peso"] > 0].reset_index(drop=True)


def ajustar(conjunto: pd.DataFrame, t0: float) -> ModeloExponencial:
    """Ajusta o modelo exponencial ao conjunto (colunas t_decimal, pop, peso)."""
    a, r = ajuste_ponderado(
        conjunto["t_decimal"] - t0, np.log(conjunto["pop"]), conjunto["peso"]
    )
    return ModeloExponencial(P0=float(np.exp(a)), r=float(r), t0=t0)


# ---------------------------------------------------------------------------
# Cenários de peso
# ---------------------------------------------------------------------------

@dataclass
class Cenario:
    """Resultado de um cenário de ponderação."""

    nome: str
    descricao: str
    conjunto: pd.DataFrame
    modelo: ModeloExponencial
    r_polyfit: float
    erros: pd.DataFrame  # erro relativo em cada censo/contagem da janela
    rmse: float          # em habitantes, sobre os censos/contagem da janela
    projecao: float      # população em ANO_FINAL (01/07)


def avaliar(
    nome: str, descricao: str, pop: pd.DataFrame, conjunto: pd.DataFrame,
    anos: tuple[int, int], t0: float, t_final: float,
) -> Cenario:
    """Ajusta o cenário e calcula erros, RMSE e projeção.

    Para comparar os cenários de forma justa, erros e RMSE são sempre medidos
    nos mesmos pontos: os censos e a contagem dentro da janela de ajuste.
    """
    modelo = ajustar(conjunto, t0)
    _, r_pf = ajuste_polyfit(
        conjunto["t_decimal"] - t0, np.log(conjunto["pop"]), conjunto["peso"]
    )
    censos = pop[pop["fonte"].isin(CENSOS) & pop["ano"].between(*anos)].copy()
    censos["modelo"] = modelo.populacao(censos["t_decimal"])
    censos["erro_rel"] = (censos["modelo"] - censos["pop"]) / censos["pop"]
    rmse = float(np.sqrt(np.mean((censos["modelo"] - censos["pop"]) ** 2)))
    return Cenario(
        nome, descricao, conjunto, modelo, float(r_pf),
        censos[["ano", "fonte", "pop", "modelo", "erro_rel"]].reset_index(drop=True),
        rmse, float(modelo.populacao(t_final)),
    )


def _num(v: float) -> str:
    """Número curto com vírgula decimal (0.3 -> "0,3")."""
    return f"{v:g}".replace(".", ",")


def cenarios_de_peso(
    pop: pd.DataFrame, anos: tuple[int, int], peso_censo: float,
    peso_estimativa: float, t_final: float,
) -> dict[str, Cenario]:
    """Roda os três cenários: (a) só censos/contagem; (b) ponderado; (c) peso 1.

    Todos usam o mesmo t0 (primeiro dado da janela), para que P0 seja
    comparável entre eles.
    """
    t0 = float(pop[pop["ano"].between(*anos)]["t_decimal"].min())
    defs = {
        "a": ("só censos e contagem", peso_censo, 0.0),
        "b": (f"censos peso {_num(peso_censo)} + estimativas peso {_num(peso_estimativa)}",
              peso_censo, peso_estimativa),
        "c": ("todos os pontos com peso 1", 1.0, 1.0),
    }
    resultado = {}
    for nome, (descricao, pc, pe) in defs.items():
        conjunto = conjunto_ajuste(pop, anos, pc, pe)
        resultado[nome] = avaliar(nome, descricao, pop, conjunto, anos, t0, t_final)
    return resultado


# ---------------------------------------------------------------------------
# Taxas entre censos
# ---------------------------------------------------------------------------

def taxas_entre_censos(pop: pd.DataFrame) -> pd.DataFrame:
    """r = ln(P2/P1)/Δt entre censos consecutivos (sem a contagem de 2007)."""
    censos = pop[pop["fonte"] == "censo"].sort_values("t_decimal").reset_index(drop=True)
    linhas = []
    for i in range(len(censos) - 1):
        c1, c2 = censos.iloc[i], censos.iloc[i + 1]
        dt = c2["t_decimal"] - c1["t_decimal"]
        linhas.append({
            "periodo": f"{c1['ano']}–{c2['ano']}",
            "P1": int(c1["pop"]),
            "P2": int(c2["pop"]),
            "dt": dt,
            "r": np.log(c2["pop"] / c1["pop"]) / dt,
        })
    return pd.DataFrame(linhas)
