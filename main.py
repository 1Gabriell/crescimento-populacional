"""Modelagem do crescimento populacional de um município (padrão: Lauro de Freitas-BA).

Uso:
    python main.py                              # usa os parâmetros abaixo
    python main.py --municipio Salvador         # outra cidade (nome ou código)
    python main.py --municipio "Bom Jesus-PI"   # nome repetido: informe a UF
    python main.py --municipio 2927408 --ano-final 2050
    python main.py --atualizar                  # força novo download da API
    python main.py --sem-janela                 # só salva, não abre os gráficos
"""

# ---------------------------------------------------------------------------
# Parâmetros (podem ser sobrescritos pela linha de comando)
# ---------------------------------------------------------------------------
MUNICIPIO = "2919207"        # código IBGE de Lauro de Freitas (ou um nome)
ANO_FINAL = 2040             # até quando projetar
ANOS_AJUSTE = (2000, 2022)   # janela de dados usada no ajuste da Parte 1
PESO_CENSO = 1.0             # peso dos censos e da contagem
PESO_ESTIMATIVA = 0.3        # peso das estimativas anuais (0 = não usar)
PASTA_SAIDA = "saida"        # onde ficam os PNG e CSV

import argparse
import sys
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import dados
import exponencial
import graficos
import migracao
from graficos import br

ANOS_COMPARACAO = (2025, 2030, 2035)


# ---------------------------------------------------------------------------
# Linha de comando
# ---------------------------------------------------------------------------

def ler_argumentos(argv=None) -> argparse.Namespace:
    """Opções da linha de comando; o padrão são as constantes acima."""
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--municipio", default=MUNICIPIO,
                   help="código IBGE (7 dígitos) ou nome, ex.: 'Salvador', 'Bom Jesus-PI'")
    p.add_argument("--ano-final", type=int, default=ANO_FINAL)
    p.add_argument("--anos-ajuste", type=int, nargs=2, default=ANOS_AJUSTE,
                   metavar=("INICIO", "FIM"))
    p.add_argument("--peso-censo", type=float, default=PESO_CENSO)
    p.add_argument("--peso-estimativa", type=float, default=PESO_ESTIMATIVA)
    p.add_argument("--saida", default=PASTA_SAIDA, help="pasta de saída")
    p.add_argument("--atualizar", action="store_true",
                   help="ignora o cache em dados/ e baixa tudo de novo")
    p.add_argument("--sem-janela", action="store_true",
                   help="não abre os gráficos na tela (apenas salva)")
    return p.parse_args(argv)


# ---------------------------------------------------------------------------
# Impressão
# ---------------------------------------------------------------------------

def titulo(texto: str) -> None:
    print(f"\n{'=' * 78}\n{texto}\n{'=' * 78}")


def imprimir(df: pd.DataFrame, formatos: dict) -> None:
    """Imprime o DataFrame aplicando ``formatos`` (coluna -> função)."""
    df = df.copy()
    for col, f in formatos.items():
        df[col] = [("" if pd.isna(v) else f(v)) for v in df[col]]
    print(df.to_string(index=False))


def pct(v: float, casas: int = 2) -> str:
    return br(100 * v, casas) + "%"


# ---------------------------------------------------------------------------
# Tabela ano a ano
# ---------------------------------------------------------------------------

def t_julho(ano: int) -> float:
    """Instante de 01/07 do ano (mesma referência das estimativas do IBGE)."""
    return dados.ano_decimal(date(ano, 7, 1))


def tabela_anual(funcao, ano_ini: int, ano_fim: int, pop: pd.DataFrame) -> pd.DataFrame:
    """População do modelo em 01/07 de cada ano, crescimento no ano e o valor
    real (censo, contagem ou estimativa) quando existir.

    Obs.: o valor real de censos/contagem é de 01/08 (01/09 em 1991), então
    pode diferir um pouco do modelo em 01/07 mesmo com ajuste perfeito.
    """
    anos = np.arange(ano_ini, ano_fim + 1)
    estimada = funcao(np.array([t_julho(a) for a in anos]))
    # Se houver censo e estimativa no mesmo ano, prevalece o censo.
    reais = (pop.assign(ordem=pop["fonte"].map({"censo": 0, "contagem": 1, "estimativa": 2}))
             .sort_values("ordem").drop_duplicates("ano").set_index("ano"))
    tabela = pd.DataFrame({"ano": anos, "pop_estimada": np.round(estimada).astype(int)})
    tabela["crescimento"] = tabela["pop_estimada"].diff()
    # crescimento no ano em % da população do ano anterior
    tabela["crescimento_pct"] = (100 * tabela["crescimento"] / tabela["pop_estimada"].shift()).round(2)
    tabela["pop_real"] = tabela["ano"].map(reais["pop"])
    tabela["fonte_real"] = tabela["ano"].map(reais["fonte"]).fillna("")
    return tabela


def imprimir_tabela_anual(tabela: pd.DataFrame) -> None:
    imprimir(tabela, {"pop_estimada": br, "crescimento": lambda v: "+" + br(v)
                      if v >= 0 else br(v), "crescimento_pct": lambda v: br(v, 2) + "%",
                      "pop_real": br})


# ---------------------------------------------------------------------------
# Partes
# ---------------------------------------------------------------------------

def mostrar_dados(mun, pop: pd.DataFrame, vitais: pd.DataFrame) -> None:
    titulo(f"DADOS – {mun.rotulo} (código {mun.codigo})")
    cen = pop[pop["fonte"].isin(exponencial.CENSOS)]
    imprimir(cen[["ano", "fonte", "t_decimal", "pop", "peso"]],
             {"pop": br, "t_decimal": lambda v: f"{v:.3f}".replace(".", ","),
              "peso": lambda v: br(v, 2)})
    est = pop[pop["fonte"] == "estimativa"]
    print(f"\nEstimativas anuais: {len(est)} anos ({est['ano'].min()}–{est['ano'].max()}), "
          f"peso {br(est['peso'].iloc[0], 2) if len(est) else '-'}")
    v = vitais.dropna()
    print(f"Eventos vitais: {len(v)} anos ({v['ano'].min()}–{v['ano'].max()})")


def parte1(pop, args, t_final, mun, saida: Path):
    """Exponencial simples: taxas entre censos, três cenários, gráfico e tabela."""
    titulo("PARTE 1 – Exponencial simples: dP/dt = r·P")

    print("\nTaxa r entre censos consecutivos  r = ln(P2/P1)/Δt")
    imprimir(exponencial.taxas_entre_censos(pop),
             {"P1": br, "P2": br, "dt": lambda v: br(v, 2), "r": pct})

    cen = exponencial.cenarios_de_peso(pop, tuple(args.anos_ajuste), args.peso_censo,
                                       args.peso_estimativa, t_final)
    print(f"\nComparação dos cenários de peso (janela {args.anos_ajuste[0]}–"
          f"{args.anos_ajuste[1]}; t0 = {graficos.data_br(cen['a'].modelo.t0)})")
    linhas = []
    for c in cen.values():
        linha = {"cenário": f"({c.nome}) {c.descricao}", "n pontos": len(c.conjunto),
                 "r": br(c.modelo.r, 5), "r polyfit": br(c.r_polyfit, 5),
                 "P0": br(c.modelo.P0), "RMSE": br(c.rmse),
                 f"P({args.ano_final})": br(c.projecao)}
        for _, e in c.erros.iterrows():
            linha[f"erro {e['ano']}"] = pct(e["erro_rel"], 1)
        linhas.append(linha)
    print(pd.DataFrame(linhas).set_index("cenário").T.to_string())
    print("(erro = (modelo − real)/real nos censos/contagem da janela; "
          "RMSE em habitantes nesses mesmos pontos)")

    principal = cen["b"]
    tabela = tabela_anual(principal.modelo.populacao,
                          int(principal.conjunto["ano"].min()), args.ano_final, pop)
    print(f"\nEstimativa ano a ano – cenário (b), população em 01/07:")
    imprimir_tabela_anual(tabela)
    tabela.to_csv(saida / "parte1_estimativas.csv", index=False)
    graficos.grafico_parte1(pop, principal, t_final, mun.rotulo,
                            saida / "parte1_exponencial.png")
    return cen


def parte2(pop, vitais, args, t_final, mun, saida: Path):
    """Exponencial com migração: balanço, taxas brutas, gráfico e tabela."""
    titulo("PARTE 2 – Exponencial com migração: dP/dt = r·P + M")
    cal = migracao.calibrar(pop, vitais)
    m = cal.modelo
    a1, a2 = int(cal.censo1["ano"]), int(cal.censo2["ano"])

    print(f"\nIntervalo entre censos: {a1}–{a2} (Δt = {br(cal.dt, 3)} anos)")
    print(f"Nascimentos {a1 + 1}–{a2}: {br(cal.nascimentos)}   "
          f"Óbitos: {br(cal.obitos)}   N − O = {br(cal.nascimentos - cal.obitos)}")
    print(f"P_média (geométrica) = {br(np.sqrt(cal.censo1['pop'] * cal.censo2['pop']))}")
    print(f"r natural = (N − O)/Δt/P_média = {br(m.r, 5)} ({pct(m.r)} a.a.)")
    print(f"M = {br(m.M)} hab/ano   (M/r = {br(m.M / m.r)})")

    print(f"\nBalanço demográfico {a1}–{a2}")
    imprimir(cal.balanco, {"habitantes": br, "percentual": lambda v: br(v, 1) + "%"})

    print("\nTaxas brutas de natalidade e mortalidade (por mil habitantes)")
    imprimir(migracao.taxas_brutas(vitais, pop),
             {"nascimentos": br, "obitos": br, "populacao": br,
              "TBN": lambda v: br(v, 2), "TBM": lambda v: br(v, 2)})

    tabela = tabela_anual(m.populacao, a1, args.ano_final, pop)
    print("\nEstimativa ano a ano – modelo com migração, população em 01/07:")
    imprimir_tabela_anual(tabela)
    tabela.to_csv(saida / "parte2_estimativas.csv", index=False)
    graficos.grafico_parte2(pop, cal, t_final, mun.rotulo, saida / "parte2_migracao.png")
    return cal


def comparacao(pop, cen, cal, args, t_final, mun, saida: Path) -> None:
    titulo("COMPARAÇÃO DAS PROJEÇÕES (01/07 de cada ano)")
    anos = sorted({a for a in ANOS_COMPARACAO if a < args.ano_final} | {args.ano_final})
    m1, m2 = cen["b"].modelo, cal.modelo
    tab = pd.DataFrame({
        "ano": anos,
        "Parte 1 (exponencial)": [m1.populacao(t_julho(a)) for a in anos],
        "Parte 2 (com migração)": [m2.populacao(t_julho(a)) for a in anos],
    })
    tab["diferença"] = tab.iloc[:, 1] - tab.iloc[:, 2]
    imprimir(tab, {c: br for c in tab.columns[1:]})
    tab.round().to_csv(saida / "comparacao.csv", index=False)
    graficos.grafico_comparacao(pop, cen["b"], cal, t_final, mun.rotulo,
                                saida / "comparacao.png")


def resumo(cen, cal) -> None:
    titulo("RESUMO DOS PARÂMETROS")
    m1 = cen["b"].modelo
    print(f"Parte 1: P(t) = {br(m1.P0)}·e^({br(m1.r, 4)}·t), "
          f"t em anos desde {graficos.data_br(m1.t0)}")
    if cal is not None:
        m2 = cal.modelo
        print(f"Parte 2: P(t) = ({br(m2.P0)} + M/r)·e^({br(m2.r, 4)}·t) − M/r, "
              f"M = {br(m2.M)} hab/ano, t em anos desde {graficos.data_br(m2.t0)}")


# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    args = ler_argumentos(argv)
    saida = Path(__file__).resolve().parent / args.saida
    saida.mkdir(parents=True, exist_ok=True)
    try:
        mun = dados.resolver_municipio(args.municipio, args.atualizar)
        pop = dados.carregar_populacao(mun.codigo, args.peso_censo,
                                       args.peso_estimativa, args.atualizar)
        vitais = dados.carregar_vitais(mun.codigo, args.atualizar)
    except (dados.ErroAPI, ValueError) as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1

    t_final = t_julho(args.ano_final)
    mostrar_dados(mun, pop, vitais)
    cen = parte1(pop, args, t_final, mun, saida)
    try:
        cal = parte2(pop, vitais, args, t_final, mun, saida)
        comparacao(pop, cen, cal, args, t_final, mun, saida)
    except ValueError as erro:  # ex.: faltam dados vitais para o intervalo
        print(f"\nParte 2 não pôde ser calculada: {erro}", file=sys.stderr)
        cal = None
    resumo(cen, cal)
    print(f"\nArquivos salvos em {saida}/")

    if not args.sem_janela:
        plt.show()
    return 0


if __name__ == "__main__":
    sys.exit(main())
