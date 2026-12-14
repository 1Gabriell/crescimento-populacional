"""Funções de plotagem (matplotlib), com números no formato brasileiro."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter

from dados import decimal_para_data

# Paleta: dados em tinta neutra; cada modelo com uma cor fixa.
COR_CENSO = "#191919"
COR_ESTIMATIVA = "#8a8a8a"
COR_PARTE1 = "#257de0"   # azul
COR_PARTE2 = "#f47230"   # laranja
COR_GRADE = "#e6e6e6"
COR_TEXTO_SEC = "#666666"
CENSOS = ("censo", "contagem")


# ---------------------------------------------------------------------------
# Formatação
# ---------------------------------------------------------------------------

def br(valor: float, casas: int = 0) -> str:
    """Formata no padrão brasileiro: 203331 -> "203.331"; 0.0182 -> "0,0182"."""
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "§").replace(".", ",").replace("§", ".")


def data_br(t: float) -> str:
    """Ano decimal -> "01/08/2010"."""
    return decimal_para_data(t).strftime("%d/%m/%Y")


def _preparar_eixos(ax, titulo: str, subtitulo: str) -> None:
    """Título, rótulos, grade discreta e eixo y no formato brasileiro."""
    ax.set_title(titulo, fontsize=13, loc="left", pad=22)
    ax.text(0, 1.02, subtitulo, transform=ax.transAxes, fontsize=9,
            color=COR_TEXTO_SEC, va="bottom")
    ax.set_xlabel("Ano")
    ax.set_ylabel("População")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: br(v)))
    ax.grid(True, color=COR_GRADE, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)


# ---------------------------------------------------------------------------
# Elementos comuns
# ---------------------------------------------------------------------------

def _pontos(ax, pop: pd.DataFrame, t_min: float, tamanhos=None) -> None:
    """Censos/contagem (cheios, com rótulo de valor) e estimativas (vazios).

    ``tamanhos``: Series indexada como ``pop`` com a área de cada marcador
    (para a Parte 1, proporcional ao peso); se None, tamanho fixo.
    """
    pop = pop[pop["t_decimal"] >= t_min]
    est = pop[pop["fonte"] == "estimativa"]
    cen = pop[pop["fonte"].isin(CENSOS)]
    s_est = 30 if tamanhos is None else tamanhos.loc[est.index]
    s_cen = 55 if tamanhos is None else tamanhos.loc[cen.index]
    ax.scatter(est["t_decimal"], est["pop"], s=s_est, facecolors="white",
               edgecolors=COR_ESTIMATIVA, linewidths=1.2, zorder=3,
               label="Estimativas anuais (IBGE)")
    ax.scatter(cen["t_decimal"], cen["pop"], s=s_cen, color=COR_CENSO,
               edgecolors="white", linewidths=1.5, zorder=4,
               label="Censos e contagem 2007")
    for _, p in cen.iterrows():
        # Rótulo abaixo e à direita (as estimativas tendem a ficar acima)
        ax.annotate(br(p["pop"]), (p["t_decimal"], p["pop"]), xytext=(6, -6),
                    textcoords="offset points", ha="left", va="top", fontsize=8,
                    color=COR_CENSO, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none",
                              alpha=0.85))


def _curva(ax, funcao, t_ini: float, t_ultimo: float, t_fim: float,
           cor: str, rotulo: str) -> None:
    """Curva contínua no período observado e tracejada na projeção."""
    obs = np.linspace(t_ini, t_ultimo, 200)
    proj = np.linspace(t_ultimo, t_fim, 200)
    ax.plot(obs, funcao(obs), color=cor, linewidth=2, label=rotulo, zorder=2)
    ax.plot(proj, funcao(proj), color=cor, linewidth=2, linestyle="--", zorder=2)


def _linha_ultimo_dado(ax, pop: pd.DataFrame) -> float:
    """Linha vertical no último dado real; devolve o instante dele."""
    ultimo = pop.loc[pop["t_decimal"].idxmax()]
    ax.axvline(ultimo["t_decimal"], color=COR_TEXTO_SEC, linewidth=1, linestyle=":")
    ax.text(ultimo["t_decimal"], 0.02, f" último dado real ({ultimo['ano']})",
            transform=ax.get_xaxis_transform(), fontsize=8, color=COR_TEXTO_SEC)
    return float(ultimo["t_decimal"])


def _salvar(fig, caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(caminho, dpi=150)


# ---------------------------------------------------------------------------
# Gráficos
# ---------------------------------------------------------------------------

def grafico_parte1(pop, cenario, t_final: float, municipio: str, caminho: Path):
    """Dados + curva exponencial do cenário ponderado (marcador ∝ peso)."""
    m = cenario.modelo
    usados = cenario.conjunto
    t_ini = float(usados["t_decimal"].min())

    fig, ax = plt.subplots(figsize=(11, 6.5))
    titulo = f"{municipio} – exponencial simples:  P(t) = {br(m.P0)}·e^({br(m.r, 4)}t)"
    sub = (f"t em anos desde {data_br(m.t0)} · r = {br(100 * m.r, 2)}% a.a. · "
           f"ajuste ponderado ({cenario.descricao}) · marcador ∝ peso")
    _preparar_eixos(ax, titulo, sub)

    # Área do marcador proporcional ao peso; pontos fora do ajuste ficam pequenos.
    peso = pd.Series(0.0, index=pop.index)
    chave = pop.set_index(["ano", "fonte"]).index
    pesos_usados = usados.set_index(["ano", "fonte"])["peso"]
    peso[:] = [pesos_usados.get(k, 0.0) for k in chave]
    tamanhos = 12 + 90 * peso / peso.max()

    t_ultimo = _linha_ultimo_dado(ax, pop)
    _pontos(ax, pop, t_ini - 0.5, tamanhos)
    _curva(ax, m.populacao, t_ini, t_ultimo, t_final, COR_PARTE1,
           "Modelo exponencial (contínua: período observado; tracejada: projeção)")
    ax.set_xlim(t_ini - 1, t_final + 1)
    leg = ax.legend(loc="upper left", frameon=False, fontsize=9)
    for marcador in leg.legend_handles[:2]:   # tamanho fixo na legenda
        marcador.set_sizes([40])
    if (peso == 0).any():
        ax.text(0.01, 0.80, "pontos pequenos: fora da janela de ajuste (peso 0)",
                transform=ax.transAxes, fontsize=8, color=COR_TEXTO_SEC)
    _salvar(fig, caminho)
    return fig


def grafico_parte2(pop, calib, t_final: float, municipio: str, caminho: Path):
    """Dados + curva do modelo com migração, calibrada nos dois últimos censos."""
    m = calib.modelo
    k = m.M / m.r
    fig, ax = plt.subplots(figsize=(11, 6.5))
    titulo = (f"{municipio} – exponencial com migração:  "
              f"P(t) = ({br(m.P0)} + {br(k)})·e^({br(m.r, 4)}t) − {br(k)}")
    sub = (f"t em anos desde {data_br(m.t0)} · r natural = {br(100 * m.r, 2)}% a.a. · "
           f"M = {br(m.M)} hab/ano · M/r = {br(k)} · "
           f"calibrado nos censos {calib.censo1['ano']} e {calib.censo2['ano']}")
    _preparar_eixos(ax, titulo, sub)

    t_ultimo = _linha_ultimo_dado(ax, pop)
    _pontos(ax, pop, m.t0 - 4)
    _curva(ax, m.populacao, m.t0, t_ultimo, t_final, COR_PARTE2,
           "Modelo com migração (contínua: período observado; tracejada: projeção)")
    ax.set_xlim(m.t0 - 4, t_final + 1)
    ax.legend(loc="upper left", frameon=False, fontsize=9)
    _salvar(fig, caminho)
    return fig


def grafico_comparacao(pop, cenario, calib, t_final: float, municipio: str,
                       caminho: Path):
    """As duas curvas sobre os dados reais."""
    m1, m2 = cenario.modelo, calib.modelo
    t_ini = float(cenario.conjunto["t_decimal"].min())
    fig, ax = plt.subplots(figsize=(11, 6.5))
    _preparar_eixos(ax, f"{municipio} – comparação dos modelos",
                    "contínua: período observado · tracejada: projeção")
    t_ultimo = _linha_ultimo_dado(ax, pop)
    _pontos(ax, pop, t_ini - 0.5)
    _curva(ax, m1.populacao, t_ini, t_ultimo, t_final, COR_PARTE1,
           f"Parte 1 – exponencial (r = {br(100 * m1.r, 2)}% a.a.)")
    _curva(ax, m2.populacao, m2.t0, t_ultimo, t_final, COR_PARTE2,
           f"Parte 2 – com migração (r = {br(100 * m2.r, 2)}% a.a., "
           f"M = {br(m2.M)} hab/ano)")
    # Rótulo direto do valor final de cada curva
    for modelo, cor in ((m1, COR_PARTE1), (m2, COR_PARTE2)):
        v = float(modelo.populacao(t_final))
        ax.annotate(br(v), (t_final, v), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=9, color=COR_CENSO)
        ax.scatter([t_final], [v], s=30, color=cor, zorder=5)
    ax.set_xlim(t_ini - 1, t_final + 3)
    ax.legend(loc="upper left", frameon=False, fontsize=9)
    _salvar(fig, caminho)
    return fig
