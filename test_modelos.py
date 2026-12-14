"""Testes de conferência (pytest).

Os valores de referência abaixo são de Lauro de Freitas-BA e servem SÓ para
conferir se os dados e os cálculos estão certos; o código dos modelos não
usa nenhum deles. Na primeira execução os dados são baixados da API e
guardados em dados/; depois o cache é reutilizado.
"""

from datetime import date

import numpy as np
import pytest

import dados
import exponencial
import migracao

MUN = "2919207"   # Lauro de Freitas
TOL = 0.01        # 1%


def t_julho(ano):
    return dados.ano_decimal(date(ano, 7, 1))


@pytest.fixture(scope="module")
def pop():
    return dados.carregar_populacao(MUN, peso_censo=1.0, peso_estimativa=0.3)


@pytest.fixture(scope="module")
def vitais():
    return dados.carregar_vitais(MUN)


@pytest.fixture(scope="module")
def cenarios(pop):
    return exponencial.cenarios_de_peso(pop, (2000, 2022), 1.0, 0.3, t_julho(2040))


@pytest.fixture(scope="module")
def calibracao(pop, vitais):
    return migracao.calibrar(pop, vitais)


# --------------------------------------------------------------------- dados

@pytest.mark.parametrize("ano, fonte, esperado", [
    (1970, "censo", 10_007), (1980, "censo", 35_431), (1991, "censo", 69_270),
    (2000, "censo", 113_543), (2007, "contagem", 144_492),
    (2010, "censo", 163_449), (2022, "censo", 203_331),
])
def test_censos(pop, ano, fonte, esperado):
    linha = pop[(pop["ano"] == ano) & (pop["fonte"] == fonte)]
    assert len(linha) == 1
    assert linha["pop"].iloc[0] == pytest.approx(esperado, rel=TOL)


def test_colunas_e_datas(pop, vitais):
    assert list(pop.columns) == ["ano", "t_decimal", "pop", "fonte", "peso"]
    assert list(vitais.columns) == ["ano", "nascimentos", "obitos"]
    t = pop.set_index(["ano", "fonte"])["t_decimal"]
    assert t[(1991, "censo")] == pytest.approx(dados.ano_decimal(date(1991, 9, 1)))
    assert t[(2010, "censo")] == pytest.approx(dados.ano_decimal(date(2010, 8, 1)))
    assert t[(2015, "estimativa")] == pytest.approx(dados.ano_decimal(date(2015, 7, 1)))


def test_cabecalho_sem_coluna_fixa():
    """A coluna do ano é achada pelo rótulo 'Ano', qualquer que seja a chave."""
    registros = [
        {"V": "Valor", "D2N": "Variável", "D4N": "Ano", "D5N": "Ano de nascimento"},
        {"V": "123", "D2N": "x", "D4N": "2005", "D5N": "Total"},
        {"V": "-", "D2N": "x", "D4N": "2006", "D5N": "Total"},
    ]
    df = dados.sidra_para_dataframe(registros)
    assert df.to_dict("records") == [{"ano": 2005, "valor": 123.0}]


# ------------------------------------------------------------------- parte 1

@pytest.mark.parametrize("periodo, esperado", [
    ("1970–1980", 0.126), ("1991–2000", 0.055), ("2010–2022", 0.018),
])
def test_r_entre_censos(pop, periodo, esperado):
    tab = exponencial.taxas_entre_censos(pop).set_index("periodo")
    # tolerância de 1% sobre o valor arredondado do enunciado (± meia casa)
    assert tab.loc[periodo, "r"] == pytest.approx(esperado, abs=0.0006)


def test_r_cenario_a(cenarios):
    assert len(cenarios["a"].conjunto) == 4  # 2000, 2007, 2010, 2022
    assert cenarios["a"].modelo.r == pytest.approx(0.026, rel=TOL)


def test_cenarios_diferentes(cenarios):
    ra, rb, rc = (cenarios[k].modelo.r for k in "abc")
    assert abs(rb - ra) > 1e-4 and abs(rc - ra) > 1e-4 and abs(rc - rb) > 1e-4


@pytest.mark.parametrize("nome", ["a", "b", "c"])
def test_formula_fechada_igual_polyfit(cenarios, nome):
    c = cenarios[nome]
    assert c.modelo.r == pytest.approx(c.r_polyfit, rel=1e-9)


def test_polyfit_precisa_da_raiz_do_peso():
    """Com pesos desiguais, w=peso (sem raiz) dá outro resultado."""
    rng = np.random.default_rng(0)
    t = np.linspace(0, 20, 15)
    y = 11 + 0.02 * t + rng.normal(0, 0.03, t.size)
    w = np.where(np.arange(t.size) % 3 == 0, 1.0, 0.3)
    a, r = exponencial.ajuste_ponderado(t, y, w)
    a_pf, r_pf = exponencial.ajuste_polyfit(t, y, w)
    assert (a, r) == pytest.approx((a_pf, r_pf), rel=1e-10)
    r_errado = np.polyfit(t, y, 1, w=w)[0]
    assert r_errado != pytest.approx(r, rel=1e-6)


# ------------------------------------------------------------------- parte 2

def test_nascimentos_obitos(calibracao):
    assert calibracao.nascimentos == 36_901
    assert calibracao.obitos == 14_463


def test_r_natural(calibracao):
    assert calibracao.modelo.r == pytest.approx(0.0103, rel=TOL)


def test_migracao(calibracao):
    assert calibracao.modelo.M == pytest.approx(1450, rel=TOL)


def test_passa_pelos_censos(calibracao):
    m = calibracao.modelo
    for censo in (calibracao.censo1, calibracao.censo2):
        assert m.populacao(censo["t_decimal"]) == pytest.approx(censo["pop"], rel=1e-9)


@pytest.mark.parametrize("ano, esperado", [(2030, 231_000), (2040, 271_000)])
def test_projecoes_parte2(calibracao, ano, esperado):
    assert calibracao.modelo.populacao(t_julho(ano)) == pytest.approx(esperado, rel=TOL)


def test_balanco_fecha(calibracao):
    b = calibracao.balanco.set_index("componente")["habitantes"]
    assert b.iloc[0] == pytest.approx(b.iloc[1] + b.iloc[2])
