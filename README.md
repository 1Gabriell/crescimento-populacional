# Crescimento populacional – modelos exponenciais com dados do IBGE

Projeto em Python que baixa dados oficiais do IBGE (API do SIDRA), ajusta dois
modelos de crescimento populacional e projeta a população de um município até
um ano escolhido. O exemplo padrão é Lauro de Freitas (BA), mas funciona para
qualquer município brasileiro.

| Modelo | Equação | Como os parâmetros são obtidos |
|---|---|---|
| Parte 1 – exponencial simples | dP/dt = r·P | mínimos quadrados ponderados em ln P (censos, contagem e estimativas) |
| Parte 2 – exponencial com migração | dP/dt = r·P + M | r natural pelos nascimentos e óbitos; M para passar pelos dois últimos censos |

![Comparação dos modelos](saida/comparacao.png)

## Como rodar

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q          # testes de conferência (Lauro de Freitas)
.venv/bin/python main.py               # roda com os parâmetros do topo de main.py
```

Também há o notebook `graficos.ipynb`, que mostra os gráficos e as tabelas
formatadas. No VS Code, selecione o kernel `.venv` e use **Run All**.

## Parâmetros

No topo de `main.py` (ou na primeira célula do notebook):

```python
MUNICIPIO = "2919207"        # código IBGE ou nome da cidade
ANO_FINAL = 2040             # até quando projetar
ANOS_AJUSTE = (2000, 2022)   # janela de dados usada no ajuste da Parte 1
PESO_CENSO = 1.0             # peso dos censos e da contagem
PESO_ESTIMATIVA = 0.3        # peso das estimativas anuais (0 = não usar)
```

## Trocar a cidade

```bash
python main.py --municipio Salvador
python main.py --municipio "Bom Jesus-PI"      # nomes repetidos: informe a UF
python main.py --municipio 2927408 --ano-final 2050 --saida saida_salvador
```

Outras opções: `--anos-ajuste 2000 2022`, `--peso-censo`, `--peso-estimativa`,
`--atualizar` (ignora o cache em `dados/`), `--sem-janela` (não abre os gráficos).

Observações:
- O cache fica em `dados/<código>_<tabela>.csv`, um conjunto por município.
- A Contagem 2007 só recenseou municípios com até ~170 mil habitantes; acima
  disso a tabela 793 traz uma estimativa, que o programa trata como estimativa.
- Os modelos precisam de pelo menos dois censos (municípios criados depois de
  2010 não são suportados).
- A Parte 2 precisa de nascimentos/óbitos (tabelas 2609/2654) para todos os
  anos entre os dois últimos censos; se faltarem, ela é pulada com aviso.

## Estrutura

```
dados.py            consulta à API do SIDRA + cache em CSV
exponencial.py      Parte 1: exponencial simples (ajuste ponderado)
migracao.py         Parte 2: exponencial com migração
graficos.py         gráficos e formatação brasileira dos números
main.py             executa tudo a partir dos parâmetros
graficos.ipynb      notebook com os gráficos e tabelas
gerar_relatorio.py  gera o PDF explicativo
test_modelos.py     testes de conferência (pytest)
saida/              gráficos (PNG), tabelas (CSV) e o PDF
```

## Documento explicativo (PDF)

[`saida/explicacao_do_modelo.pdf`](saida/explicacao_do_modelo.pdf) explica o
programa e destrincha todos os cálculos, com os conceitos de Cálculo envolvidos.
Entre eles: equações diferenciais, otimização, Teorema do Valor Médio e valor
médio por integral. Para gerar de novo:

```bash
.venv/bin/python gerar_relatorio.py                    # gera saida/explicacao_do_modelo.pdf
.venv/bin/python gerar_relatorio.py --municipio Salvador
```

Fonte dos dados: IBGE – Sistema IBGE de Recuperação Automática (SIDRA).
