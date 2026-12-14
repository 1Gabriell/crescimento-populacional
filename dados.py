"""Consulta à API do SIDRA/IBGE, com cache local em CSV.

Fornece:
- ``resolver_municipio``: aceita código IBGE (7 dígitos) ou nome ("Salvador",
  "Bom Jesus-PI", "Bom Jesus/PI") e devolve código, nome e UF;
- ``carregar_populacao``: censos, contagem 2007 e estimativas anuais, já com
  tempo decimal e peso;
- ``carregar_vitais``: nascidos vivos e óbitos por ano.

Nenhum valor de população é escrito à mão: tudo vem da API (ou do cache que
foi gerado a partir dela).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import requests

URL_SIDRA = "https://apisidra.ibge.gov.br/values"
URL_MUNICIPIOS = (
    "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?view=nivelado"
)
TIMEOUT = 30  # segundos
PASTA_DADOS = Path(__file__).resolve().parent / "dados"

# nome -> (caminho na API, obrigatória?)
# A contagem de 2007 não cobriu municípios grandes (ex.: Salvador), por isso é
# opcional; as demais são necessárias para os modelos.
TABELAS = {
    # Municípios criados depois de 2010 não aparecem aqui; a falta de censos é
    # verificada em carregar_populacao, com mensagem própria.
    "censos_1970_2010": ("/t/200/n6/{MUN}/v/93/p/all/c2/0/c1/0/c58/0", False),
    "censo_2022": ("/t/4709/n6/{MUN}/v/93/p/all", True),
    "contagem_2007": ("/t/793/n6/{MUN}/v/all/p/all", False),
    "estimativas": ("/t/6579/n6/{MUN}/v/all/p/all", True),
    "nascidos_vivos": ("/t/2609/n6/{MUN}/v/allxp/p/all", True),
    "obitos": ("/t/2654/n6/{MUN}/v/allxp/p/all", True),
}


# A Contagem da População 2007 só recenseou municípios com até ~170 mil
# habitantes; para os maiores, a tabela 793 traz uma ESTIMATIVA (sem
# distinção na resposta da API). Acima deste limite o valor de 2007 é tratado
# como estimativa, e não como contagem.
LIMITE_CONTAGEM_2007 = 170_000


class ErroAPI(RuntimeError):
    """Falha ao consultar a API do IBGE (fora do ar, timeout, resposta inválida)."""


@dataclass(frozen=True)
class Municipio:
    """Identificação de um município do IBGE."""

    codigo: str
    nome: str
    uf: str

    @property
    def rotulo(self) -> str:
        """Nome no formato "Lauro de Freitas (BA)"."""
        return f"{self.nome} ({self.uf})"


# ---------------------------------------------------------------------------
# Datas de referência e tempo decimal
# ---------------------------------------------------------------------------

def data_referencia(ano: int, fonte: str) -> date:
    """Data de referência do dado: censo 1991 = 01/09; demais censos e
    contagem = 01/08; estimativas = 01/07."""
    if fonte == "estimativa":
        return date(ano, 7, 1)
    if fonte == "censo" and ano == 1991:
        return date(ano, 9, 1)
    return date(ano, 8, 1)


def ano_decimal(d: date) -> float:
    """Converte uma data em ano decimal (ex.: 01/08/2010 -> 2010,58)."""
    inicio = date(d.year, 1, 1).toordinal()
    dias_no_ano = date(d.year + 1, 1, 1).toordinal() - inicio
    return d.year + (d.toordinal() - inicio) / dias_no_ano


def decimal_para_data(t: float) -> date:
    """Inverso de ``ano_decimal`` (arredondando para o dia mais próximo)."""
    ano = int(t)
    inicio = date(ano, 1, 1).toordinal()
    dias_no_ano = date(ano + 1, 1, 1).toordinal() - inicio
    return date.fromordinal(inicio + round((t - ano) * dias_no_ano))


# ---------------------------------------------------------------------------
# Acesso à API
# ---------------------------------------------------------------------------

def _baixar_json(url: str):
    """GET com timeout e mensagens de erro claras."""
    try:
        resposta = requests.get(url, timeout=TIMEOUT)
    except requests.Timeout as exc:
        raise ErroAPI(
            f"A API do IBGE não respondeu em {TIMEOUT} s ({url}). "
            "Tente de novo mais tarde ou use o cache em dados/."
        ) from exc
    except requests.ConnectionError as exc:
        raise ErroAPI(
            f"Sem conexão com a API do IBGE ({url}). Verifique a internet "
            "ou se o serviço está fora do ar."
        ) from exc
    if resposta.status_code != 200:
        raise ErroAPI(
            f"A API do IBGE respondeu HTTP {resposta.status_code} para {url}: "
            f"{resposta.text[:200]!r}"
        )
    try:
        return resposta.json()
    except ValueError as exc:
        # O SIDRA às vezes devolve texto puro com a mensagem de erro.
        raise ErroAPI(
            f"Resposta não-JSON da API ({url}): {resposta.text[:200]!r}"
        ) from exc


def sidra_para_dataframe(registros: list[dict]) -> pd.DataFrame:
    """Converte a resposta do SIDRA em DataFrame com colunas ``ano`` e ``valor``.

    O primeiro registro é o cabeçalho; a coluna do ano é localizada pelo
    rótulo "Ano" (não se fixa D2N/D3N, que muda de tabela para tabela).
    """
    if not registros or len(registros) < 2:
        return pd.DataFrame(columns=["ano", "valor"])
    cabecalho, linhas = registros[0], registros[1:]
    colunas_ano = [k for k, rotulo in cabecalho.items() if rotulo == "Ano"]
    if not colunas_ano:
        raise ErroAPI(f"Cabeçalho sem coluna 'Ano': {cabecalho}")
    col_ano = colunas_ano[0]

    df = pd.DataFrame(linhas)
    saida = pd.DataFrame({
        "ano": pd.to_numeric(df[col_ano], errors="coerce"),
        # "-", "...", "X" etc. viram NaN
        "valor": pd.to_numeric(df["V"], errors="coerce"),
    })
    saida = saida.dropna().astype({"ano": int})
    # Por segurança, um valor por ano (as consultas já filtram os totais).
    return saida.drop_duplicates("ano").sort_values("ano").reset_index(drop=True)


def obter_tabela(nome: str, municipio: str, atualizar: bool = False) -> pd.DataFrame:
    """Lê a tabela ``nome`` do cache ``dados/<municipio>_<nome>.csv`` ou da API."""
    caminho_api, obrigatoria = TABELAS[nome]
    PASTA_DADOS.mkdir(exist_ok=True)
    cache = PASTA_DADOS / f"{municipio}_{nome}.csv"
    if cache.exists() and not atualizar:
        return pd.read_csv(cache)

    url = URL_SIDRA + caminho_api.format(MUN=municipio)
    try:
        df = sidra_para_dataframe(_baixar_json(url))
    except ErroAPI:
        if obrigatoria:
            raise
        df = pd.DataFrame(columns=["ano", "valor"])  # tabela opcional ausente
    if df.empty and obrigatoria:
        raise ErroAPI(f"Tabela '{nome}' veio vazia para o município {municipio}.")
    df.to_csv(cache, index=False)
    return df


# ---------------------------------------------------------------------------
# Municípios
# ---------------------------------------------------------------------------

def _normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e sem espaços extras (para comparar nomes)."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore")
    return " ".join(sem_acento.decode().lower().replace("'", "").split())


def lista_municipios(atualizar: bool = False) -> pd.DataFrame:
    """Lista de todos os municípios (código, nome, UF), com cache."""
    PASTA_DADOS.mkdir(exist_ok=True)
    cache = PASTA_DADOS / "municipios.csv"
    if cache.exists() and not atualizar:
        return pd.read_csv(cache, dtype={"codigo": str})
    registros = _baixar_json(URL_MUNICIPIOS)
    df = pd.DataFrame({
        "codigo": [str(r["municipio-id"]) for r in registros],
        "nome": [r["municipio-nome"] for r in registros],
        "uf": [r["UF-sigla"] for r in registros],
    })
    df.to_csv(cache, index=False)
    return df


def resolver_municipio(texto: str, atualizar: bool = False) -> Municipio:
    """Aceita código de 7 dígitos ou nome (opcionalmente com UF: "Nome-UF",
    "Nome/UF" ou "Nome (UF)") e devolve o ``Municipio`` correspondente."""
    texto = texto.strip()
    tabela = lista_municipios(atualizar)

    if texto.isdigit():
        achados = tabela[tabela["codigo"] == texto]
        if achados.empty:
            raise ValueError(f"Código de município inexistente: {texto}")
    else:
        nome, uf = texto, None
        for sep in ("/", "-", "("):
            if sep in texto:
                base, resto = texto.rsplit(sep, 1)
                resto = resto.strip(" )")
                if len(resto) == 2 and resto.isalpha():
                    nome, uf = base.strip(), resto.upper()
                    break
        alvo = _normalizar(nome)
        achados = tabela[tabela["nome"].map(_normalizar) == alvo]
        if uf:
            achados = achados[achados["uf"] == uf]
        if achados.empty:
            raise ValueError(f"Município não encontrado: {texto!r}")
        if len(achados) > 1:
            opcoes = ", ".join(f"{n}-{u} ({c})" for c, n, u in achados.values)
            raise ValueError(
                f"Há {len(achados)} municípios chamados {nome!r}: {opcoes}. "
                "Informe a UF (ex.: 'Bom Jesus-PI') ou o código."
            )
    codigo, nome, uf = achados.iloc[0][["codigo", "nome", "uf"]]
    return Municipio(str(codigo), nome, uf)


# ---------------------------------------------------------------------------
# DataFrames finais
# ---------------------------------------------------------------------------

def _com_fonte(df: pd.DataFrame, fonte: str) -> pd.DataFrame:
    """Acrescenta a fonte e o tempo decimal (pela data de referência)."""
    df = df.rename(columns={"valor": "pop"}).copy()
    df["fonte"] = fonte
    df["t_decimal"] = [ano_decimal(data_referencia(a, fonte)) for a in df["ano"]]
    return df


def carregar_populacao(
    municipio: str,
    peso_censo: float = 1.0,
    peso_estimativa: float = 0.3,
    atualizar: bool = False,
) -> pd.DataFrame:
    """População do município: colunas ``ano``, ``t_decimal``, ``pop``,
    ``fonte`` ("censo"/"contagem"/"estimativa") e ``peso``."""
    contagem = obter_tabela("contagem_2007", municipio, atualizar)
    fonte_2007 = "contagem"
    if not contagem.empty and contagem["valor"].max() > LIMITE_CONTAGEM_2007:
        fonte_2007 = "estimativa"
        print(f"Aviso: valor de 2007 da tabela 793 acima de "
              f"{LIMITE_CONTAGEM_2007:,} hab. é estimativa (município não "
              "recenseado na Contagem 2007); tratado como estimativa.".replace(",", "."))
    partes = [
        _com_fonte(obter_tabela("censos_1970_2010", municipio, atualizar), "censo"),
        _com_fonte(obter_tabela("censo_2022", municipio, atualizar), "censo"),
        _com_fonte(contagem, fonte_2007),
        _com_fonte(obter_tabela("estimativas", municipio, atualizar), "estimativa"),
    ]
    pop = pd.concat([p for p in partes if not p.empty], ignore_index=True)
    pop = pop[pop["pop"] > 0]  # município ainda não existia -> sem dado
    n_censos = (pop["fonte"] == "censo").sum()
    if n_censos < 2:
        raise ErroAPI(
            f"O município {municipio} tem só {n_censos} censo(s) no IBGE (provavelmente "
            "foi criado depois de 2010). Os modelos precisam de pelo menos dois censos."
        )
    pop["peso"] = pop["fonte"].map(
        {"censo": peso_censo, "contagem": peso_censo, "estimativa": peso_estimativa}
    )
    pop = pop.astype({"ano": int, "pop": float})
    colunas = ["ano", "t_decimal", "pop", "fonte", "peso"]
    return pop[colunas].sort_values("t_decimal").reset_index(drop=True)


def carregar_vitais(municipio: str, atualizar: bool = False) -> pd.DataFrame:
    """Eventos vitais por ano: colunas ``ano``, ``nascimentos``, ``obitos``."""
    nasc = obter_tabela("nascidos_vivos", municipio, atualizar)
    obit = obter_tabela("obitos", municipio, atualizar)
    vitais = nasc.rename(columns={"valor": "nascimentos"}).merge(
        obit.rename(columns={"valor": "obitos"}), on="ano", how="outer"
    )
    return vitais.astype({"ano": int}).sort_values("ano").reset_index(drop=True)
