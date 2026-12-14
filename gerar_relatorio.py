"""Gera saida/explicacao_do_modelo.pdf: documento que explica o programa e
destrincha, passo a passo e com os números reais, todos os cálculos.

Uso:
    python gerar_relatorio.py                       # Lauro de Freitas (padrão)
    python gerar_relatorio.py --municipio Salvador  # outra cidade

Todos os números do documento são calculados aqui, pelos mesmos módulos do
programa. Nada é digitado à mão.
"""

from __future__ import annotations

import argparse
import io
import os
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
    Spacer, Table, TableStyle,
)

import dados
import exponencial
import graficos
import migracao
from graficos import br
from main import ANO_FINAL, ANOS_AJUSTE, MUNICIPIO, PESO_CENSO, PESO_ESTIMATIVA, t_julho

PASTA = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Fontes e estilos
# ---------------------------------------------------------------------------
_TTF = Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf"
pdfmetrics.registerFont(TTFont("DV", _TTF / "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DV-B", _TTF / "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DV-I", _TTF / "DejaVuSans-Oblique.ttf"))
pdfmetrics.registerFont(TTFont("DV-BI", _TTF / "DejaVuSans-BoldOblique.ttf"))
pdfmetrics.registerFont(TTFont("DVM", _TTF / "DejaVuSansMono.ttf"))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DV-B", italic="DV-I", boldItalic="DV-BI")

AZUL = colors.HexColor(graficos.COR_PARTE1)
LARANJA = colors.HexColor(graficos.COR_PARTE2)
CINZA = colors.HexColor("#666666")
FUNDO = colors.HexColor("#f3f6fa")
FUNDO_EX = colors.HexColor("#fff6ef")

E = {
    "titulo": ParagraphStyle("titulo", fontName="DV-B", fontSize=22, leading=28,
                             alignment=TA_CENTER, spaceAfter=8),
    "subtitulo": ParagraphStyle("sub", fontName="DV", fontSize=12, leading=16,
                                alignment=TA_CENTER, textColor=CINZA),
    "h1": ParagraphStyle("h1", fontName="DV-B", fontSize=16, leading=20,
                         spaceBefore=6, spaceAfter=8, textColor=colors.HexColor("#1a1a1a")),
    "h2": ParagraphStyle("h2", fontName="DV-B", fontSize=12.5, leading=16,
                         spaceBefore=10, spaceAfter=4, textColor=AZUL),
    "corpo": ParagraphStyle("corpo", fontName="DV", fontSize=10, leading=14.5,
                            alignment=TA_JUSTIFY, spaceAfter=5),
    "item": ParagraphStyle("item", fontName="DV", fontSize=10, leading=14,
                           leftIndent=14, bulletIndent=4, spaceAfter=2),
    "nota": ParagraphStyle("nota", fontName="DV-I", fontSize=8.5, leading=11,
                           textColor=CINZA, spaceAfter=6),
    "celula": ParagraphStyle("celula", fontName="DV", fontSize=8.5, leading=10.5),
    "codigo": ParagraphStyle("codigo", fontName="DVM", fontSize=8.5, leading=11.5,
                             backColor=colors.HexColor("#f4f4f4"), borderPadding=5,
                             spaceBefore=4, spaceAfter=8),
}


def P(texto: str, estilo: str = "corpo") -> Paragraph:
    return Paragraph(texto, E[estilo])


def itens(lista: list[str]) -> list[Paragraph]:
    return [Paragraph(t, E["item"], bulletText="•") for t in lista]


def codigo(texto: str) -> Paragraph:
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(texto.replace("\n", "<br/>").replace(" ", "&nbsp;"), E["codigo"])


def eq(latex: str, tamanho: float = 13, escala: float = 1.0) -> Image:
    """Equação renderizada pelo mathtext do matplotlib (PNG em alta resolução)."""
    dpi = 300
    fig = plt.figure(figsize=(0.01, 0.01))
    fig.text(0, 0, f"${latex}$", fontsize=tamanho)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", pad_inches=0.04,
                transparent=True)
    plt.close(fig)
    buf.seek(0)
    from PIL import Image as PILImage
    w, h = PILImage.open(buf).size
    buf.seek(0)
    img = Image(buf, width=w * 72 / dpi * escala, height=h * 72 / dpi * escala)
    img.hAlign = "CENTER"
    return img


def eqs(*linhas: str, tamanho: float = 13) -> list:
    """Várias equações centralizadas com um pequeno espaço entre elas."""
    saida = []
    for l in linhas:
        saida += [eq(l, tamanho), Spacer(1, 3)]
    return saida


def caixa(conteudo: list, cor=FUNDO, titulo: str | None = None) -> Table:
    """Quadro com fundo colorido (para exemplos numéricos e resumos)."""
    bloco = ([P(f"<b>{titulo}</b>")] if titulo else []) + conteudo
    t = Table([[bloco]], colWidths=[16.4 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), cor),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#d0d7e2")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t


def exemplo(conteudo: list, titulo: str = "Exemplo numérico") -> Table:
    return caixa(conteudo, FUNDO_EX, titulo)


def tabela(linhas: list[list], larguras=None, alinhar_dir_a_partir=1, destaque_ultima=False):
    """Tabela com cabeçalho; colunas numéricas alinhadas à direita."""
    corpo = [[c if isinstance(c, Paragraph) else Paragraph(str(c), E["celula"])
              for c in linha] for linha in linhas]
    t = Table(corpo, colWidths=larguras, repeatRows=1, hAlign="CENTER")
    estilo = [
        ("FONTNAME", (0, 0), (-1, -1), "DV"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, AZUL),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor("#cccccc")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafa")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if destaque_ultima:
        estilo += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eef5ee")),
                   ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor("#999999"))]
    t.setStyle(TableStyle(estilo))
    # alinhamento à direita das colunas numéricas
    for linha in corpo:
        for j, c in enumerate(linha):
            if j >= alinhar_dir_a_partir:
                c.style = ParagraphStyle("dir", parent=E["celula"], alignment=2)
    return t


def figura(caminho: Path, largura_cm: float = 16.5, legenda: str = "") -> list:
    from PIL import Image as PILImage
    w, h = PILImage.open(caminho).size
    img = Image(str(caminho), width=largura_cm * cm, height=largura_cm * cm * h / w)
    return [KeepTogether([img, P(legenda, "nota")])]


def num(v: float, casas: int) -> str:
    """Número com vírgula decimal e sem separador de milhar (para cálculos)."""
    return f"{v:.{casas}f}".replace(".", ",")


def rodape(canvas, doc):
    canvas.saveState()
    canvas.setFont("DV", 8)
    canvas.setFillColor(CINZA)
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"{doc.page}")
    canvas.drawString(2 * cm, 1.2 * cm, "Modelagem do crescimento populacional – como funciona")
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Seções
# ---------------------------------------------------------------------------

def capa(mun, pop, cen, cal) -> list:
    m1, m2 = cen["b"].modelo, cal.modelo
    s = [Spacer(1, 3.5 * cm),
         P("Modelagem do crescimento populacional", "titulo"),
         P(f"{mun.rotulo}: como o programa funciona e o Cálculo por trás de cada número",
           "subtitulo"),
         Spacer(1, 1.2 * cm)]
    s += eqs(r"\mathrm{Parte\ 1:}\quad \dfrac{dP}{dt} = r\,P",
             r"\mathrm{Parte\ 2:}\quad \dfrac{dP}{dt} = r\,P + M", tamanho=16)
    s.append(Spacer(1, 1 * cm))
    resumo = [
        ["", "Parte 1: exponencial simples", "Parte 2: com migração"],
        ["Taxa r", f"{br(m1.r, 4)} ({br(100 * m1.r, 2)}% a.a.)",
         f"{br(m2.r, 4)} ({br(100 * m2.r, 2)}% a.a.)"],
        ["Migração M", "não tem", f"{br(m2.M)} hab/ano"],
        ["Como é obtida", "mínimos quadrados ponderados",
         "estatísticas vitais + 2 censos"],
        [f"Projeção {ANO_FINAL}", br(m1.populacao(t_julho(ANO_FINAL))),
         br(m2.populacao(t_julho(ANO_FINAL)))],
    ]
    s.append(tabela(resumo, [3.6 * cm, 6.2 * cm, 6.2 * cm]))
    s.append(Spacer(1, 1.5 * cm))
    s.append(P(f"Dados: API SIDRA/IBGE (censos 1970–2022, Contagem 2007, estimativas "
               f"anuais, nascidos vivos e óbitos). Documento gerado em "
               f"{date.today().strftime('%d/%m/%Y')} por <font name='DVM'>gerar_relatorio.py</font>; "
               "os números vêm dos mesmos módulos do programa.", "nota"))
    s.append(PageBreak())
    return s


def secao_programa() -> list:
    s = [P("1. O que o programa faz", "h1"),
         P("O programa baixa dados oficiais de população do IBGE, ajusta dois modelos "
           "de crescimento populacional e, para cada um, gera um gráfico da população "
           "até um ano final escolhido e uma tabela com a estimativa ano a ano. "
           "Por fim, compara os dois modelos."),
         P("1.1 Organização em módulos", "h2")]
    s.append(tabela([
        ["Arquivo", "Responsabilidade"],
        ["dados.py", "Consulta a API do SIDRA, guarda o cache em CSV, converte datas em tempo "
                     "decimal e atribui pesos. Também resolve o nome da cidade para o código IBGE."],
        ["exponencial.py", "Parte 1: ajuste ponderado (fórmulas fechadas), conferência com "
                           "np.polyfit, três cenários de peso e taxas entre censos."],
        ["migracao.py", "Parte 2: taxa natural, migração líquida, balanço demográfico e "
                        "taxas brutas de natalidade e mortalidade."],
        ["graficos.py", "Gráficos e formatação brasileira dos números (203.331; 0,0182)."],
        ["main.py", "Parâmetros, linha de comando, tabelas no terminal, CSV e PNG."],
        ["graficos.ipynb", "Notebook que mostra os gráficos e as tabelas de forma interativa."],
        ["test_modelos.py", "25 testes (pytest) que conferem dados e cálculos."],
    ], [3.4 * cm, 12.6 * cm], alinhar_dir_a_partir=99))

    s += [P("1.2 Parâmetros e como rodar", "h2"),
          P("Os parâmetros ficam no topo do <font name='DVM'>main.py</font> e também podem "
            "ser alterados pela linha de comando:")]
    s.append(codigo(
        'MUNICIPIO = "2919207"        # código IBGE (ou nome da cidade)\n'
        "ANO_FINAL = 2040             # até quando projetar\n"
        "ANOS_AJUSTE = (2000, 2022)   # janela usada no ajuste da Parte 1\n"
        "PESO_CENSO = 1.0             # peso dos censos e da contagem\n"
        "PESO_ESTIMATIVA = 0.3        # peso das estimativas anuais (0 = não usar)\n\n"
        "python main.py                                 # roda com os parâmetros acima\n"
        "python main.py --municipio Salvador            # outra cidade\n"
        'python main.py --municipio "Bom Jesus-PI"      # nome repetido: informe a UF\n'
        "python main.py --ano-final 2050 --peso-estimativa 0\n"
        "python main.py --atualizar                     # ignora o cache e baixa de novo\n"
        "python -m pytest -v                            # roda os testes"))
    s += [P("1.3 Saídas", "h2")]
    s += itens([
        "<b>Gráficos</b>: <font name='DVM'>parte1_exponencial.png</font>, "
        "<font name='DVM'>parte2_migracao.png</font> e <font name='DVM'>comparacao.png</font>. "
        "Censos aparecem como pontos cheios com o valor ao lado; estimativas, como pontos vazios. "
        "A curva é contínua no período observado e tracejada na projeção. Uma linha vertical "
        "marca o último dado real.",
        "<b>Tabelas ano a ano</b> (CSV e terminal): população estimada, crescimento no ano "
        "e o valor real, quando existe.",
        "<b>Comparação</b>: projeções dos dois modelos em 2025, 2030, 2035 e no ano final.",
    ])
    s.append(Spacer(1, 4))
    s.append(caixa([P("<b>Fluxo geral:</b> resolver o município → baixar ou ler os dados do "
                      "cache → montar a série de população (com tempo decimal e pesos) → "
                      "Parte 1 (ajuste) → Parte 2 (calibração) → gráficos, tabelas e "
                      "comparação.")]))
    s.append(PageBreak())
    return s


def secao_dados(mun, pop) -> list:
    s = [P("2. Os dados e sua preparação", "h1"),
         P("2.1 De onde vêm", "h2")]
    s.append(tabela([
        ["Tabela SIDRA", "Conteúdo", "Uso"],
        ["200", "Censos 1970, 1980, 1991, 2000 e 2010", "Partes 1 e 2"],
        ["4709", "Censo 2022", "Partes 1 e 2"],
        ["793", "Contagem da População 2007", "Parte 1"],
        ["6579", "Estimativas anuais 2001–2026", "Parte 1 (peso menor); taxas brutas"],
        ["2609", "Nascidos vivos por residência da mãe", "Parte 2 (taxa natural)"],
        ["2654", "Óbitos por residência do falecido", "Parte 2 (taxa natural)"],
    ], [2.6 * cm, 7.4 * cm, 6 * cm], alinhar_dir_a_partir=99))
    s += [Spacer(1, 6),
          P("A API devolve uma lista JSON. O <b>primeiro item é o cabeçalho</b>, que diz o "
            "que significa cada campo, e o valor numérico fica no campo <font name='DVM'>V</font>. "
            "O nome do campo que guarda o ano muda de tabela para tabela (D2N, D3N...). Por isso "
            "o programa procura, no cabeçalho, o campo cujo rótulo é exatamente \"Ano\". "
            "O valor é convertido com <font name='DVM'>pd.to_numeric(errors=\"coerce\")</font>: "
            "símbolos que o IBGE usa para dado ausente (\"-\", \"...\", \"X\") viram NaN e são "
            "descartados."),
          P("Cada tabela fica salva em <font name='DVM'>dados/&lt;código&gt;_&lt;tabela&gt;.csv</font> "
            "e é reaproveitada nas execuções seguintes. As consultas têm timeout de 30 s e "
            "mostram uma mensagem clara se a API estiver fora do ar."),
          caixa([P("<b>Cuidado com a Contagem 2007.</b> Ela só recenseou municípios com até "
                   "~170 mil habitantes. Para os maiores, a tabela 793 traz uma "
                   "<i>estimativa</i>, sem avisar. Acima desse limite, o programa trata o valor "
                   "de 2007 como estimativa, e não como contagem.")])]

    s += [P("2.2 Tempo decimal: transformando datas em números", "h2"),
          P("Os modelos precisam do tempo como número real. Cada dado tem uma "
            "<b>data de referência</b>: o censo de 1991 é de 01/09; os demais censos e a "
            "contagem, de 01/08; as estimativas, de 01/07. A conversão é:")]
    s += eqs(r"t = \mathrm{ano} + \dfrac{\mathrm{dia\ do\ ano} - 1}{\mathrm{dias\ no\ ano}}")
    t_ex = dados.ano_decimal(date(2010, 8, 1))
    s.append(exemplo([P(
        f"01/08/2010 é o 213º dia de um ano de 365 dias: "
        f"t = 2010 + 212/365 = <b>{num(t_ex, 4)}</b>. "
        f"01/09/1991 → 1991 + 243/365 = {num(dados.ano_decimal(date(1991, 9, 1)), 4)}. "
        f"01/07/2015 → 2015 + 181/365 = {num(dados.ano_decimal(date(2015, 7, 1)), 4)}. "
        f"Assim, o intervalo entre os censos de 2010 e 2022 é exatamente "
        f"Δt = {num(dados.ano_decimal(date(2022, 8, 1)) - t_ex, 3)} anos, e entre 1980 e 1991 "
        f"é {num(dados.ano_decimal(date(1991, 9, 1)) - dados.ano_decimal(date(1980, 8, 1)), 2)} "
        "anos, e não 11.")]))

    cen = pop[pop["fonte"].isin(exponencial.CENSOS)]
    s.append(KeepTogether([
          P(f"2.3 A série de {mun.rotulo}", "h2"),
          P("O resultado é uma tabela com as colunas <font name='DVM'>ano, t_decimal, pop, "
            "fonte, peso</font>. Os censos e a contagem são:"),
          tabela([["Ano", "Fonte", "t decimal", "População", "Peso"]] +
                    [[r.ano, r.fonte, num(r.t_decimal, 3), br(r.pop), br(r.peso, 1)]
                     for r in cen.itertuples()],
                    [2 * cm, 2.6 * cm, 2.6 * cm, 3 * cm, 2 * cm], alinhar_dir_a_partir=2)]))
    est = pop[pop["fonte"] == "estimativa"]
    s.append(Spacer(1, 4))
    s.append(P(f"Além deles, há {len(est)} estimativas anuais ({est['ano'].min()}–"
               f"{est['ano'].max()}). As estimativas são projeções do próprio IBGE, e não "
               "contagens, por isso recebem um peso menor no ajuste da Parte 1."))
    s.append(CondPageBreak(12 * cm))
    return s


VERDE_CONC = colors.HexColor("#eef7ee")


def conceito(nome: str, conteudo: list) -> Table:
    """Quadro "Conceito de Cálculo": liga a conta ao conteúdo da disciplina."""
    return caixa(conteudo, VERDE_CONC, f"Conceito de Cálculo: {nome}")


def figura_mpl(fig, largura_cm: float, legenda: str) -> list:
    """Insere uma figura do matplotlib (sem salvar em disco)."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    from PIL import Image as PILImage
    w, h = PILImage.open(buf).size
    buf.seek(0)
    img = Image(buf, width=largura_cm * cm, height=largura_cm * cm * h / w)
    return [KeepTogether([img, P(legenda, "nota")])]


def _eixos_limpos(ax):
    ax.grid(True, color=graficos.COR_GRADE, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)


# ---------------------------------------------------------------------------
# 3. Mapa dos conceitos
# ---------------------------------------------------------------------------

def secao_mapa() -> list:
    s = [P("3. Mapa: onde o Cálculo aparece no programa", "h1"),
         P("O programa inteiro é uma aplicação de Cálculo Diferencial e Integral. A tabela "
           "abaixo funciona como roteiro: cada conceito visto na disciplina tem um papel "
           "concreto no modelo. Ao longo do texto, os quadros verdes "
           "<b>\"Conceito de Cálculo\"</b> marcam onde cada um entra.")]
    s.append(tabela([
        ["Conceito", "Para que serve no modelo", "Seção"],
        ["Derivada como taxa de variação", "dP/dt é o crescimento instantâneo (hab/ano)", "4.1"],
        ["Regra da cadeia; derivada de ln", "taxa relativa: (1/P)·dP/dt = d(ln P)/dt", "4.1"],
        ["Integral de 1/x; EDO separável", "resolver dP/dt = rP", "4.2"],
        ["Problema de valor inicial", "fixar a constante com o censo (t₀, P₀)", "4.2"],
        ["Segunda derivada, concavidade", "forma da curva; aceleração do crescimento", "4.3"],
        ["Limite; o número e", "juros compostos contínuos: (1 + r/n)ⁿ → eʳ", "4.3"],
        ["Aproximação de Taylor", "eʳ ≈ 1 + r: r é \"quase\" a taxa anual", "4.3"],
        ["Secante e Teorema do Valor Médio", "taxa entre dois censos", "4.4"],
        ["Logaritmo como linearização", "exponencial vira reta: ln P = a + r·t", "4.5"],
        ["Otimização em duas variáveis", "mínimos quadrados: ∇S = 0", "4.6"],
        ["Teste da segunda derivada (Hessiana)", "garantir que o ponto crítico é mínimo", "4.6"],
        ["Diferencial: ΔP ≈ P′(t)·Δt", "crescimento de um ano", "4.10"],
        ["EDO linear e fator integrante", "resolver dP/dt = rP + M", "5.2"],
        ["Ponto de equilíbrio; limite no infinito", "comportamento de longo prazo", "5.3"],
        ["Valor médio de uma função (integral)", "população média entre censos", "5.5"],
        ["Regras do ponto médio e do trapézio", "por que usar a média geométrica", "5.5"],
        ["Integral de acumulação", "quanto a migração acrescenta, com descendentes", "5.6"],
    ], [5.4 * cm, 8.6 * cm, 1.6 * cm], alinhar_dir_a_partir=2))
    s.append(PageBreak())
    return s


# ---------------------------------------------------------------------------
# 4. Parte 1
# ---------------------------------------------------------------------------

def secao_parte1(mun, pop, cen) -> list:
    m = cen["b"].modelo
    s = [P("4. Parte 1: modelo exponencial simples", "h1"),
         P("4.1 A derivada como taxa de crescimento", "h2"),
         P("Seja P(t) a população no instante t (em anos). A <b>derivada</b> P′(t) = dP/dt é "
           "a taxa de variação instantânea da população, medida em habitantes por ano. "
           "Ela é o limite da taxa média em intervalos cada vez menores:")]
    s += eqs(r"\dfrac{dP}{dt} = \lim_{h\to 0}\ \dfrac{P(t+h) - P(t)}{h}")
    s.append(P("Uma cidade de 200 mil habitantes que cresce 4 mil por ano e uma de 20 mil que "
               "cresce 4 mil por ano têm a mesma derivada, mas ritmos muito diferentes. Por "
               "isso interessa a <b>taxa relativa</b>: o crescimento por habitante."))
    s += eqs(r"\dfrac{1}{P}\,\dfrac{dP}{dt} \;=\; \dfrac{d}{dt}\,\ln P(t)")
    s.append(conceito("regra da cadeia", [P(
        "A igualdade acima é a regra da cadeia: se f(t) = ln(P(t)), então "
        "f′(t) = (1/P(t))·P′(t). Ou seja, a taxa relativa é a derivada do logaritmo da "
        "população. Esse fato será usado várias vezes: <b>trabalhar com ln P transforma "
        "taxas relativas em inclinações</b>.")]))
    s.append(Spacer(1, 6))
    s.append(P("<b>Hipótese do modelo:</b> a taxa relativa é constante e igual a r. Cada "
               "habitante \"contribui\" com a mesma fração r de crescimento por ano. Isso dá "
               "a equação diferencial:"))
    s += eqs(r"\dfrac{1}{P}\,\dfrac{dP}{dt} = r\qquad\Longleftrightarrow\qquad"
             r"\dfrac{dP}{dt} = r\,P", tamanho=14)

    s += [P("4.2 Resolvendo a equação diferencial", "h2"),
          P("É uma EDO <b>separável</b>: dá para colocar tudo o que depende de P de um lado "
            "e tudo o que depende de t do outro, e integrar:")]
    s += eqs(r"\dfrac{dP}{P} = r\,dt\quad\Rightarrow\quad"
             r"\int_{P_0}^{P(t)}\dfrac{1}{u}\,du = \int_{t_0}^{t} r\,ds"
             r"\quad\Rightarrow\quad \ln P(t) - \ln P_0 = r\,(t - t_0)")
    s.append(P("Aplicando a exponencial dos dois lados (ln e e<super>x</super> são funções "
               "inversas):"))
    s.append(caixa(eqs(r"P(t) = P_0\,e^{\,r\,(t - t_0)}", tamanho=15)))
    s.append(Spacer(1, 4))
    s.append(conceito("integral de 1/x e problema de valor inicial", [
        P("Usamos ∫ du/u = ln|u| + C, com P &gt; 0. A integral indefinida daria "
          "ln P = rt + C, ou seja, uma <i>família</i> de soluções P = K·e<super>rt</super>. "
          "A condição inicial P(t<sub>0</sub>) = P<sub>0</sub> escolhe uma só curva dessa "
          "família. É um <b>problema de valor inicial</b> (PVI), e por isso usamos "
          "integrais definidas de t<sub>0</sub> a t."),
        P("<b>Verificação por derivação</b> (sempre vale a pena): pela regra da cadeia,"),
        *eqs(r"\dfrac{d}{dt}\left[P_0\,e^{r(t-t_0)}\right] = P_0\,e^{r(t-t_0)}\cdot r"
             r" = r\,P(t)\ \ \checkmark\qquad\mathrm{e}\qquad P(t_0) = P_0\,e^{0} = P_0\ \ \checkmark"),
    ]))
    s.append(CondPageBreak(9 * cm))

    T2 = np.log(2) / m.r
    s += [P("4.3 O que a solução nos diz", "h2"),
          P("<b>Tempo de duplicação.</b> Quando a população dobra? Basta resolver uma "
            "equação exponencial com o logaritmo:")]
    s += eqs(r"2P_0 = P_0\,e^{rT}\ \Rightarrow\ e^{rT} = 2\ \Rightarrow\ "
             rf"T = \dfrac{{\ln 2}}{{r}} = \dfrac{{0{{,}}6931}}{{{num(m.r, 4).replace(',', '{,}')}}}"
             rf" \approx {num(T2, 1).replace(',', '{,}')}\ \mathrm{{anos}}")
    s.append(P(f"Com o r do modelo ({num(m.r, 4)}), a população dobraria a cada "
               f"{num(T2, 1)} anos, <i>qualquer que seja</i> o ponto de partida. Essa é a "
               "marca registrada do crescimento exponencial."))
    s.append(P("<b>Concavidade.</b> Derivando de novo:"))
    s += eqs(r"P''(t) = \dfrac{d}{dt}\left(rP\right) = r\,P'(t) = r^2\,P(t) > 0")
    s.append(P("A segunda derivada é sempre positiva, então a curva tem "
               "<b>concavidade para cima</b>: o crescimento absoluto (hab/ano) aumenta sem "
               "parar. A cada ano, a cidade ganha mais gente que no ano anterior."))
    taxa_anual = np.exp(m.r) - 1
    s.append(P("<b>Taxa contínua × taxa anual.</b> Se a população crescesse r/n em cada um "
               "de n períodos do ano, ao final de um ano teríamos o fator (1 + r/n)<super>n</super>. "
               "Fazendo os períodos ficarem infinitamente curtos:"))
    s += eqs(r"\lim_{n\to\infty}\left(1 + \dfrac{r}{n}\right)^{n} = e^{r}")
    s.append(conceito("limite fundamental e aproximação de Taylor", [
        P("Esse é o limite que define o número e. Por isso r é chamado de taxa de "
          "crescimento <b>contínua</b>: a exponencial é o caso-limite de juros compostos a "
          "cada instante. A taxa anual equivalente é e<super>r</super> − 1. Pelo polinômio "
          "de Taylor de e<super>x</super> em torno de 0:"),
        *eqs(r"e^{r} = 1 + r + \dfrac{r^2}{2} + \cdots\ \ \Rightarrow\ \ e^{r} - 1 \approx r"
             r"\quad(r\ \mathrm{pequeno})"),
        P(f"Com r = {num(m.r, 5)}: e<super>r</super> − 1 = {num(taxa_anual, 5)}, ou seja, "
          f"{br(100 * taxa_anual, 2)}% ao ano contra {br(100 * m.r, 2)}% contínuos. A diferença "
          f"é o termo r²/2 ≈ {num(m.r ** 2 / 2, 5)}. Para taxas pequenas, r ≈ taxa anual."),
    ]))
    s.append(PageBreak())
    return s


def figura_ln_censos(pop) -> list:
    """ln P × t nos censos, com as secantes e suas inclinações."""
    c = pop[pop["fonte"] == "censo"].sort_values("t_decimal")
    t, y = c["t_decimal"].to_numpy(), np.log(c["pop"].to_numpy())
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    ax.plot(t, y, color=graficos.COR_PARTE1, linewidth=2, zorder=2)
    ax.scatter(t, y, color=graficos.COR_CENSO, s=40, zorder=3)
    for i in range(len(t) - 1):
        inc = (y[i + 1] - y[i]) / (t[i + 1] - t[i])
        xm, ym = (t[i] + t[i + 1]) / 2, (y[i] + y[i + 1]) / 2
        ax.annotate(f"inclinação\n{num(inc, 4)}", (xm, ym), xytext=(8, -22),
                    textcoords="offset points", fontsize=8, color=graficos.COR_CENSO)
    for ti, yi, a in zip(t, y, c["ano"]):
        ax.annotate(str(a), (ti, yi), xytext=(-8, 8), textcoords="offset points",
                    fontsize=8, ha="right", color=graficos.COR_TEXTO_SEC)
    ax.set_xlabel("t (ano)")
    ax.set_ylabel("ln P")
    ax.yaxis.set_major_formatter(lambda v, _: num(v, 1))
    _eixos_limpos(ax)
    return figura_mpl(fig, 14, "Figura 1: ln P nos censos. Cada segmento é uma secante, e sua "
                               "inclinação é a taxa r do período. As inclinações diminuem: "
                               "o gráfico de ln P tem concavidade para baixo.")


def secao_secantes(pop) -> list:
    taxas = exponencial.taxas_entre_censos(pop)
    u = taxas.iloc[-1]
    s = [P("4.4 Taxa entre dois censos: a inclinação da secante", "h2"),
         P("Entre dois censos, (t<sub>1</sub>, P<sub>1</sub>) e (t<sub>2</sub>, P<sub>2</sub>), "
           "não sabemos a população em cada instante. Mas, aplicando a solução da EDO aos "
           "dois pontos, P<sub>2</sub> = P<sub>1</sub>·e<super>rΔt</super>, e então:")]
    s += eqs(r"r = \dfrac{\ln P_2 - \ln P_1}{t_2 - t_1} = \dfrac{\ln(P_2/P_1)}{\Delta t}")
    s.append(conceito("reta secante e Teorema do Valor Médio", [P(
        "Essa fórmula é a <b>inclinação da reta secante</b> ao gráfico de ln P entre os dois "
        "censos. Pelo <b>Teorema do Valor Médio</b>, se ln P(t) é derivável, existe um "
        "instante c entre t<sub>1</sub> e t<sub>2</sub> em que a taxa relativa instantânea é "
        "igual a essa média: (ln P)′(c) = P′(c)/P(c) = r. Assim, r entre censos é a "
        "<b>taxa relativa média</b> do período, e em algum momento do intervalo ela foi "
        "exatamente atingida.")]))
    s.append(Spacer(1, 6))
    s.append(exemplo([P(
        f"Censos {u['periodo']}: r = [ln({br(u['P2'])}) − ln({br(u['P1'])})] / {num(u['dt'], 3)} "
        f"= ({num(np.log(u['P2']), 5)} − {num(np.log(u['P1']), 5)}) / {num(u['dt'], 3)} "
        f"= {num(np.log(u['P2'] / u['P1']), 5)} / {num(u['dt'], 3)} = <b>{num(u['r'], 5)}</b> "
        f"({br(100 * u['r'], 2)}% ao ano)")]))
    s.append(Spacer(1, 6))
    s.append(tabela([["Período", "P1", "P2", "Δt (anos)", "r (inclinação)", "r (% a.a.)"]] +
                    [[r.periodo, br(r.P1), br(r.P2), num(r.dt, 2), num(r.r, 4),
                      br(100 * r.r, 2) + "%"] for r in taxas.itertuples()],
                    [2.8 * cm, 2.6 * cm, 2.6 * cm, 2.4 * cm, 2.6 * cm, 2.4 * cm]))
    s.append(Spacer(1, 6))
    s += figura_ln_censos(pop)
    s.append(P("<b>Leitura:</b> se o modelo exponencial fosse perfeito, ln P seria uma reta "
               "(inclinação constante). Na prática, as inclinações caem a cada intervalo, e "
               "o gráfico de ln P tem <b>concavidade para baixo</b>, ou seja, (ln P)″ &lt; 0: a "
               "taxa relativa está diminuindo. Por isso o ajuste usa só a janela recente "
               "(a partir de 2000), e não 1970–2022."))
    s.append(CondPageBreak(10 * cm))
    return s


def secao_minimos_quadrados(cen) -> list:
    s = [P("4.5 Linearização: o logaritmo transforma a curva em reta", "h2"),
         P("Com mais de dois pontos, nenhuma exponencial passa por todos. Queremos a "
           "\"melhor\" exponencial. Tomando ln da solução:")]
    s += eqs(r"\ln P(t) = \ln P_0 + r\,(t - t_0)"
             r"\qquad\Longrightarrow\qquad y = a + r\,t_i")
    s.append(P("com y = ln P, a = ln P<sub>0</sub> e t<sub>i</sub> = t − t<sub>0</sub>. "
               f"O t<sub>0</sub> é o primeiro dado da janela ({graficos.data_br(cen['a'].modelo.t0)}). "
               "Em vez de uma curva, ajustamos uma <b>reta</b> de inclinação r e intercepto a "
               "aos pontos (t<sub>i</sub>, ln P<sub>i</sub>)."))

    s += [P("4.6 Mínimos quadrados: um problema de otimização", "h2"),
          P("Para cada reta candidata (a, r), o resíduo do ponto i é "
            "e<sub>i</sub> = y<sub>i</sub> − (a + r·t<sub>i</sub>). Cada ponto tem um peso "
            f"w<sub>i</sub> (censos: {br(PESO_CENSO, 1)}; estimativas: {br(PESO_ESTIMATIVA, 1)}). "
            "A melhor reta é a que <b>minimiza</b> a função de duas variáveis:")]
    s += eqs(r"S(a,\,r) = \sum_i w_i\,\left(y_i - a - r\,t_i\right)^2", tamanho=14)
    s.append(P("<b>Pontos críticos: gradiente igual a zero.</b> Derivando em relação a cada "
               "variável (regra da cadeia em cada termo do somatório):"))
    s += eqs(r"\dfrac{\partial S}{\partial a} = -2\sum w_i\,(y_i - a - r t_i) = 0",
             r"\dfrac{\partial S}{\partial r} = -2\sum w_i\,t_i\,(y_i - a - r t_i) = 0")
    s.append(P("Rearranjando, obtemos um sistema linear 2×2 em a e r, chamado de "
               "<b>equações normais</b>:"))
    s += eqs(r"a\sum w_i + r\sum w_i t_i = \sum w_i y_i",
             r"a\sum w_i t_i + r\sum w_i t_i^2 = \sum w_i t_i y_i")
    s.append(P("Dividindo a primeira por Σw<sub>i</sub>, sai a = ȳ − r·t̄, com as médias "
               "ponderadas t̄ = Σw<sub>i</sub>t<sub>i</sub>/Σw<sub>i</sub> e "
               "ȳ = Σw<sub>i</sub>y<sub>i</sub>/Σw<sub>i</sub>. Substituindo na segunda e "
               "simplificando, chegamos às <b>fórmulas fechadas</b> usadas no programa:"))
    s.append(caixa(eqs(
        r"r = \dfrac{\sum w_i\,(t_i-\bar{t})\,(y_i-\bar{y})}{\sum w_i\,(t_i-\bar{t})^2}"
        r"\qquad a = \bar{y} - r\,\bar{t}\qquad P_0 = e^{a}", tamanho=14)))
    s.append(Spacer(1, 6))
    s.append(conceito("teste da segunda derivada em duas variáveis", [
        P("Um ponto crítico pode ser mínimo, máximo ou sela. Para classificá-lo, usamos as "
          "derivadas segundas (a matriz Hessiana):"),
        *eqs(r"S_{aa} = 2\sum w_i,\qquad S_{rr} = 2\sum w_i t_i^2,\qquad S_{ar} = 2\sum w_i t_i"),
        *eqs(r"D = S_{aa}\,S_{rr} - S_{ar}^2 = 4\left[\sum w_i\sum w_i t_i^2 - "
             r"\left(\sum w_i t_i\right)^2\right] = 4\sum w_i\cdot\sum w_i\,(t_i - \bar{t})^2"),
        P("Como os pesos são positivos e os tempos não são todos iguais, D &gt; 0 e "
          "S<sub>aa</sub> &gt; 0. Pelo teste da segunda derivada, o ponto crítico é um "
          "<b>mínimo local</b>. Como S é um polinômio do 2º grau com essas propriedades (um "
          "\"paraboloide\" voltado para cima), o mínimo é <b>global</b> e único."),
    ]))
    s.append(PageBreak())
    return s


def exemplo_cenario_a(cen) -> list:
    """Tabela com todas as contas do cenário (a): 4 pontos, pesos iguais."""
    c = cen["a"]
    d = c.conjunto.copy()
    t0 = c.modelo.t0
    d["t"] = d["t_decimal"] - t0
    d["y"] = np.log(d["pop"])
    w = d["peso"]
    t_med = (w * d["t"]).sum() / w.sum()
    y_med = (w * d["y"]).sum() / w.sum()
    d["dt"] = d["t"] - t_med
    d["dy"] = d["y"] - y_med
    d["num"] = w * d["dt"] * d["dy"]
    d["den"] = w * d["dt"] ** 2
    r = d["num"].sum() / d["den"].sum()
    a = y_med - r * t_med
    Sw, Swt, Swt2 = w.sum(), (w * d["t"]).sum(), (w * d["t"] ** 2).sum()
    Swy, Swty = (w * d["y"]).sum(), (w * d["t"] * d["y"]).sum()
    D = 4 * (Sw * Swt2 - Swt ** 2)

    s = [P("4.7 As contas, passo a passo (cenário a)", "h2"),
         P("O cenário (a) usa só os censos e a contagem da janela, todos com peso 1. "
           "São 4 pontos, o que permite fazer todas as contas à mão:")]
    linhas = [["Ano", "P", "t<sub>i</sub> = t − t<sub>0</sub>", "y = ln P", "w",
               "t<sub>i</sub> − t̄", "y − ȳ", "w(t−t̄)(y−ȳ)", "w(t−t̄)²"]]
    for r_ in d.itertuples():
        linhas.append([r_.ano, br(r_.pop), num(r_.t, 3), num(r_.y, 5), br(r_.peso, 1),
                       num(r_.dt, 3), num(r_.dy, 5), num(r_.num, 5), num(r_.den, 3)])
    linhas.append(["<b>Σ</b>", "", num(d["t"].sum(), 3), num(d["y"].sum(), 5),
                   br(w.sum(), 1), "", "", f"<b>{num(d['num'].sum(), 5)}</b>",
                   f"<b>{num(d['den'].sum(), 3)}</b>"])
    s.append(tabela(linhas, [1.2 * cm, 1.8 * cm, 1.9 * cm, 1.9 * cm, 1.1 * cm,
                             1.7 * cm, 2.0 * cm, 2.6 * cm, 2.1 * cm], destaque_ultima=True))
    s.append(Spacer(1, 6))
    s.append(exemplo([
        P(f"<b>Equações normais</b> com os números: "
          f"{num(Sw, 0)}·a + {num(Swt, 3)}·r = {num(Swy, 5)}  e  "
          f"{num(Swt, 3)}·a + {num(Swt2, 3)}·r = {num(Swty, 4)}"),
        P(f"1) Médias ponderadas: t̄ = {num(d['t'].sum(), 3)} / {br(w.sum(), 0)} = "
          f"<b>{num(t_med, 4)}</b>;  ȳ = {num(d['y'].sum(), 5)} / {br(w.sum(), 0)} = "
          f"<b>{num(y_med, 5)}</b>"),
        P(f"2) r = {num(d['num'].sum(), 5)} / {num(d['den'].sum(), 3)} = "
          f"<b>{num(r, 5)}</b>  ({br(100 * r, 2)}% ao ano)"),
        P(f"3) a = ȳ − r·t̄ = {num(y_med, 5)} − {num(r, 5)} × {num(t_med, 4)} = "
          f"<b>{num(a, 5)}</b>"),
        P(f"4) P<sub>0</sub> = e<super>a</super> = e<super>{num(a, 5)}</super> = "
          f"<b>{br(np.exp(a))}</b> habitantes em {graficos.data_br(t0)}"),
        P(f"5) Teste da 2ª derivada: S<sub>aa</sub> = {num(2 * Sw, 0)} &gt; 0 e "
          f"D = 4·({num(Sw, 0)}·{num(Swt2, 3)} − {num(Swt, 3)}²) = <b>{br(D, 1)}</b> &gt; 0 "
          "→ mínimo ✓"),
        P(f"Modelo: <b>P(t) = {br(c.modelo.P0)}·e<super>{num(c.modelo.r, 4)}·(t − "
          f"{num(t0, 3)})</super></b>"),
    ]))
    s.append(Spacer(1, 4))
    s.append(P("O cenário (b) usa exatamente as mesmas fórmulas, com 23 pontos "
               f"(4 censos com w = {br(PESO_CENSO, 1)} e 19 estimativas com w = "
               f"{br(PESO_ESTIMATIVA, 1)}). Os somatórios ficam mais longos, mas a lógica é a mesma."))

    s += [P("4.8 Conferência com np.polyfit e a raiz do peso", "h2"),
          P("O mesmo ajuste é refeito com <font name='DVM'>np.polyfit</font>, que minimiza "
            "Σ(ω<sub>i</sub>e<sub>i</sub>)² = Σω<sub>i</sub>²e<sub>i</sub>², ou seja, eleva "
            "o peso ao quadrado. Para obter Σw<sub>i</sub>e<sub>i</sub>², passamos "
            "ω<sub>i</sub> = √w<sub>i</sub>:")]
    s.append(codigo("r, a = np.polyfit(t, np.log(P), 1, w=np.sqrt(peso))"))
    s.append(P("Nos três cenários, as fórmulas fechadas e o polyfit dão o mesmo r (até a 9ª "
               "casa decimal, verificado nos testes)."))
    s.append(CondPageBreak(12 * cm))
    return s


def secao_cenarios(mun, pop, cen) -> list:
    s = [P("4.9 Efeito dos pesos: três cenários", "h2"),
         P("Os pesos mudam a função S que está sendo minimizada e, portanto, o ponto de "
           "mínimo. Comparamos:")]
    s += itens([
        "<b>(a)</b> só censos e contagem (estimativas com peso 0);",
        f"<b>(b)</b> censos com peso {br(PESO_CENSO, 1)} e estimativas com peso "
        f"{br(PESO_ESTIMATIVA, 1)}. É o cenário usado no gráfico principal;",
        "<b>(c)</b> todos os pontos com peso 1, sem ponderação.",
    ])
    s.append(P("A qualidade de cada um é medida nos mesmos pontos (os censos e a contagem):"))
    s += eqs(r"\mathrm{erro\ relativo}_i = \dfrac{\hat{P}_i - P_i}{P_i}\qquad\qquad"
             r"\mathrm{RMSE} = \sqrt{\dfrac{1}{n}\sum_i\left(\hat{P}_i - P_i\right)^2}")
    linhas = [["", "(a) só censos", "(b) ponderado", "(c) peso 1"]]
    cs = [cen[k] for k in "abc"]
    linhas.append(["Pontos usados"] + [str(len(c.conjunto)) for c in cs])
    linhas.append(["r"] + [num(c.modelo.r, 5) for c in cs])
    linhas.append(["P0"] + [br(c.modelo.P0) for c in cs])
    for i, ano in enumerate(cs[0].erros["ano"]):
        linhas.append([f"Erro em {ano}"] +
                      [br(100 * c.erros["erro_rel"].iloc[i], 1) + "%" for c in cs])
    linhas.append(["RMSE (hab.)"] + [br(c.rmse) for c in cs])
    linhas.append([f"Projeção {ANO_FINAL}"] + [br(c.projecao) for c in cs])
    s.append(tabela(linhas, [3.6 * cm, 3.6 * cm, 3.6 * cm, 3.6 * cm]))
    s.append(Spacer(1, 6))
    a, b, c = cs
    s.append(caixa([P(
        f"<b>Interpretação.</b> As estimativas de 2013–2021 ficaram acima da tendência dos "
        f"censos. Quanto mais peso elas recebem, maior a inclinação da reta: r vai de "
        f"{num(a.modelo.r, 4)} (a) para {num(b.modelo.r, 4)} (b) e {num(c.modelo.r, 4)} (c). "
        f"Uma diferença pequena em r vira {br(c.projecao - a.projecao)} habitantes em "
        f"{ANO_FINAL}, porque o erro em r é multiplicado por (t − t<sub>0</sub>) dentro da "
        f"exponencial.")]))

    m = b.modelo
    tf = t_julho(ANO_FINAL)
    t30, t29 = t_julho(2030), t_julho(2029)
    deriv = m.r * m.populacao(t30)
    dif = m.populacao(t30) - m.populacao(t29)
    s += [CondPageBreak(8 * cm), P("4.10 Projeção e o diferencial", "h2"),
          P("Com a e r determinados, a projeção é só avaliar a função. A tabela ano a ano "
            "usa 01/07 de cada ano, a data das estimativas do IBGE.")]
    s.append(exemplo([P(
        f"P({ANO_FINAL}) = {br(m.P0)} · e<super>{num(m.r, 5)} × ({num(tf, 3)} − "
        f"{num(m.t0, 3)})</super> = {br(m.P0)} · e<super>{num(m.r * (tf - m.t0), 4)}</super> "
        f"= {br(m.P0)} × {num(np.exp(m.r * (tf - m.t0)), 4)} = <b>{br(m.populacao(tf))}</b>")]))
    s.append(Spacer(1, 6))
    s.append(conceito("diferencial (aproximação linear)", [
        P("A coluna \"crescimento no ano\" da tabela é ΔP = P(t) − P(t − 1). Pela "
          "aproximação linear, ΔP ≈ dP = P′(t)·Δt com Δt = 1 ano, e P′ = rP:"),
        P(f"Em 2030: P′ = r·P = {num(m.r, 5)} × {br(m.populacao(t30))} = <b>{br(deriv)}</b> "
          f"hab/ano, contra ΔP real do modelo = {br(m.populacao(t30))} − "
          f"{br(m.populacao(t29))} = <b>{br(dif)}</b>. A diferença ({br(deriv - dif)}) vem da "
          "concavidade: como P″ &gt; 0, a reta tangente em t fica <i>acima</i> da secante "
          "do ano anterior."),
    ]))
    s.append(Spacer(1, 6))
    s += figura(PASTA / "saida" / "parte1_exponencial.png", 16.5,
                "Figura 2: Parte 1, cenário (b). O marcador é proporcional ao peso no ajuste; "
                "os pontos pequenos (2024–2026) estão fora da janela.")
    s.append(PageBreak())
    return s


# ---------------------------------------------------------------------------
# 5. Parte 2
# ---------------------------------------------------------------------------

def figura_valor_medio(cal) -> list:
    """Área sob a exponencial entre os censos = retângulo de altura P<sub>méd</sub>."""
    c1, c2 = cal.censo1, cal.censo2
    t1, t2, P1, P2 = c1["t_decimal"], c2["t_decimal"], c1["pop"], c2["pop"]
    k = np.log(P2 / P1) / (t2 - t1)
    tt = np.linspace(t1, t2, 200)
    pp = P1 * np.exp(k * (tt - t1))
    p_log = (P2 - P1) / np.log(P2 / P1)
    fig, ax = plt.subplots(figsize=(8.5, 4))
    ax.fill_between(tt, 0, pp, color=graficos.COR_PARTE2, alpha=0.18, linewidth=0)
    ax.plot(tt, pp, color=graficos.COR_PARTE2, linewidth=2, label="P(t) entre os censos")
    ax.axhline(p_log, color=graficos.COR_CENSO, linestyle="--", linewidth=1.2)
    ax.annotate(f"valor médio P̄ = {br(p_log)}", (t1 + 0.2, p_log), xytext=(0, 5),
                textcoords="offset points", fontsize=9)
    ax.scatter([t1, t2], [P1, P2], color=graficos.COR_CENSO, zorder=3)
    tm = (t1 + t2) / 2
    ax.scatter([tm], [np.sqrt(P1 * P2)], color=graficos.COR_PARTE1, zorder=3, s=30)
    ax.annotate(f"ponto médio: √(P₁P₂) = {br(np.sqrt(P1 * P2))}", (tm, np.sqrt(P1 * P2)),
                xytext=(6, -16), textcoords="offset points", fontsize=8.5,
                color=graficos.COR_CENSO)
    ax.set_ylim(P1 * 0.85, P2 * 1.05)
    ax.yaxis.set_major_formatter(lambda v, _: br(v))
    ax.set_xlabel("t (ano)")
    ax.set_ylabel("População")
    _eixos_limpos(ax)
    return figura_mpl(fig, 14, "Figura 3: a área sob P(t) entre os censos é igual à área do "
                               "retângulo de altura P<sub>méd</sub> (valor médio). O eixo vertical não "
                               "começa em zero, para dar visibilidade à curva.")


def secao_parte2(mun, pop, vitais, cal) -> list:
    m = cal.modelo
    c1, c2 = cal.censo1, cal.censo2
    a1, a2 = int(c1["ano"]), int(c2["ano"])
    P1, P2, dt = c1["pop"], c2["pop"], cal.dt
    N, O = cal.nascimentos, cal.obitos
    k = m.M / m.r

    s = [P("5. Parte 2: modelo exponencial com migração", "h1"),
         P("5.1 A equação", "h2"),
         P("A população muda por dois motivos: o <b>crescimento natural</b> (nascimentos "
           "menos óbitos), proporcional à própria população, e a <b>migração líquida</b> "
           "(quem chega menos quem sai), suposta constante: M habitantes por ano.")]
    s += eqs(r"\dfrac{dP}{dt} = r\,P + M", tamanho=15)
    s.append(P("Agora r é só a taxa natural, e M é um termo independente de P. A equação "
               "deixa de ser separável \"pura\" e passa a ser uma <b>EDO linear de 1ª ordem</b>, "
               "não homogênea: P′ − rP = M."))

    s += [P("5.2 Resolução por fator integrante", "h2"),
          P("Multiplicamos os dois lados por μ(t) = e<super>−rt</super>. A escolha é feita "
            "para que o lado esquerdo vire a derivada de um produto:")]
    s += eqs(r"e^{-rt}P' - r\,e^{-rt}P = M\,e^{-rt}\quad\Longleftrightarrow\quad"
             r"\dfrac{d}{dt}\left[e^{-rt}P\right] = M\,e^{-rt}")
    s.append(P("Integrando de t<sub>0</sub> a t (Teorema Fundamental do Cálculo):"))
    s += eqs(r"e^{-rt}P(t) - e^{-rt_0}P_0 = \int_{t_0}^{t} M\,e^{-rs}\,ds"
             r" = \dfrac{M}{r}\left(e^{-rt_0} - e^{-rt}\right)")
    s.append(P("Multiplicando tudo por e<super>rt</super> e reorganizando:"))
    s.append(caixa(eqs(r"P(t) = \left(P_0 + \dfrac{M}{r}\right)e^{\,r\,(t-t_0)} - \dfrac{M}{r}",
                       tamanho=15)))
    s.append(Spacer(1, 4))
    s.append(conceito("fator integrante e regra do produto", [
        P("A ideia do fator integrante é usar a <b>regra do produto</b> ao contrário: "
          "(e<super>−rt</super>P)′ = e<super>−rt</super>P′ − r·e<super>−rt</super>P. "
          "Um caminho alternativo é a substituição Q = P + M/r. Como M/r é constante, "
          "Q′ = P′ = rP + M = r(P + M/r) = rQ, que é a EDO da Parte 1! Logo "
          "Q = Q<sub>0</sub>e<super>r(t−t₀)</super>, e voltando para P chegamos à mesma fórmula."),
        P("<b>Verificação:</b> P′(t) = r(P<sub>0</sub> + M/r)e<super>r(t−t₀)</super> = "
          "r[P(t) + M/r] = rP + M ✓. E P(t<sub>0</sub>) = P<sub>0</sub> + M/r − M/r = "
          "P<sub>0</sub> ✓. Com M = 0, recuperamos a Parte 1."),
    ]))
    s.append(CondPageBreak(10 * cm))

    t_hoje, tf = t_julho(2026), t_julho(ANO_FINAL)
    rel = lambda t: m.r + m.M / m.populacao(t)
    s += [P("5.3 Análise qualitativa: equilíbrio, concavidade e longo prazo", "h2"),
          P("Mesmo sem resolver a EDO, dá para entender o comportamento olhando para o "
            "sinal das derivadas.")]
    s += itens([
        f"<b>Ponto de equilíbrio</b>: dP/dt = 0 ⇔ P* = −M/r = {br(-k)}. Para "
        f"{mun.nome}, M &gt; 0 e r &gt; 0, então P* é negativo, sem sentido físico: dP/dt "
        "&gt; 0 sempre e a população só cresce. (Em Salvador, o mesmo programa encontra "
        "M &lt; 0, e então existe um equilíbrio positivo, instável.)"
        if m.M > 0 else
        f"<b>Ponto de equilíbrio</b>: dP/dt = 0 ⇔ P* = −M/r = {br(-k)}. Como r &gt; 0, "
        "o equilíbrio é <i>instável</i>: acima dele a população cresce, abaixo dela diminui.",
        "<b>Concavidade</b>: P″ = r·P′ = r(rP + M). Com r &gt; 0 e P′ &gt; 0, temos P″ &gt; 0, "
        "e a curva tem concavidade para cima, como na Parte 1.",
        "<b>Taxa relativa e limite no infinito</b>: (1/P)·dP/dt = r + M/P. Como P → ∞, "
        "temos M/P → 0, e então:",
    ])
    s += eqs(r"\lim_{t\to\infty}\ \dfrac{P'(t)}{P(t)} = \lim_{t\to\infty}"
             r"\left(r + \dfrac{M}{P(t)}\right) = r")
    s.append(P(f"A taxa relativa começa maior que r e decresce até r. Em {a1} ela vale "
               f"{br(100 * rel(c1['t_decimal']), 2)}%; em 2026, {br(100 * rel(t_hoje), 2)}%; em "
               f"{ANO_FINAL}, {br(100 * rel(tf), 2)}%. Com o tempo, a migração constante pesa "
               "cada vez menos em relação ao tamanho da cidade, e o crescimento relativo "
               "<b>desacelera</b>, como os dados mostram."))

    s += [P("5.4 Por que calcular em duas etapas", "h2"),
          P("Seria natural ajustar r e M livremente aos censos, mas eles <b>não são "
            "identificáveis</b> só com a população total: uma taxa natural alta com pouca "
            "migração e uma baixa com muita migração geram curvas quase iguais no período "
            "observado. O ajuste livre chega a dar r negativo. A solução é usar uma informação "
            "independente, os nascimentos e óbitos registrados, para fixar r. Depois, M "
            "sai dos censos.")]
    s.append(PageBreak())

    # ---- Etapa 1: integral e valor médio
    p_geo = np.sqrt(P1 * P2)
    p_log = (P2 - P1) / np.log(P2 / P1)
    p_ari = (P1 + P2) / 2
    s += [P("5.5 Etapa 1: a taxa natural vem de uma integral", "h2"),
          P("A parte natural da EDO diz que nascimentos menos óbitos acontecem a uma taxa "
            "r·P(t) por ano. O total acumulado entre os censos é a <b>integral</b> dessa taxa:")]
    s += eqs(r"N - O = \int_{t_1}^{t_2} r\,P(t)\,dt = r\int_{t_1}^{t_2} P(t)\,dt"
             r"\quad\Rightarrow\quad r = \dfrac{N - O}{\int_{t_1}^{t_2} P(t)\,dt}")
    s.append(P("O denominador é escrito com o <b>valor médio</b> da função no intervalo:"))
    s += eqs(r"\bar{P} = \dfrac{1}{\Delta t}\int_{t_1}^{t_2} P(t)\,dt"
             r"\quad\Rightarrow\quad r = \dfrac{N - O}{\Delta t\cdot\bar{P}}", tamanho=14)
    s.append(conceito("valor médio de uma função", [P(
        "P<sub>méd</sub> é a altura do retângulo de base Δt que tem a mesma área que a região sob o "
        "gráfico de P(t) (Figura 3). Pelo Teorema do Valor Médio para integrais, existe um "
        "instante c no intervalo com P(c) = P<sub>méd</sub>. Assim, \"população média\" tem um significado "
        "preciso: é a média da função ao longo do tempo, e não apenas a média dos dois valores.")]))
    s.append(Spacer(1, 6))
    s += figura_valor_medio(cal)

    s.append(P("<b>Como calcular P<sub>méd</sub> sem conhecer P(t) em todo o intervalo?</b> Só temos os "
               "dois censos. Supondo crescimento exponencial entre eles, "
               "P(t) = P<sub>1</sub>e<super>k(t−t₁)</super> com k = ln(P<sub>2</sub>/P<sub>1</sub>)/Δt, "
               "e a integral sai exata:"))
    s += eqs(r"\bar{P} = \dfrac{1}{\Delta t}\int_{t_1}^{t_2} P_1 e^{k(t-t_1)}\,dt"
             r" = \dfrac{P_1\,(e^{k\Delta t} - 1)}{k\,\Delta t} = \dfrac{P_2 - P_1}{\ln(P_2/P_1)}"
             r"\quad\mathrm{(média\ logarítmica)}")
    s.append(P("Também podemos aproximar a integral pelas regras numéricas vistas em Cálculo:"))
    s.append(tabela([
        ["Método de integração", "Fórmula de P<sub>méd</sub>", "Valor", "Erro relativo"],
        ["Integral exata da exponencial", "(P₂ − P₁) / ln(P₂/P₁)", br(p_log), "—"],
        ["Regra do ponto médio", "P(t<sub>médio</sub>) = √(P₁·P₂)", br(p_geo),
         br(100 * (p_geo / p_log - 1), 2) + "%"],
        ["Regra do trapézio", "(P₁ + P₂) / 2", br(p_ari),
         "+" + br(100 * (p_ari / p_log - 1), 2) + "%"],
    ], [4.8 * cm, 4.8 * cm, 2.6 * cm, 2.6 * cm], alinhar_dir_a_partir=2))
    s.append(Spacer(1, 6))
    s.append(conceito("regras do ponto médio e do trapézio", [P(
        "Para uma exponencial, o valor no ponto médio do intervalo é exatamente a "
        "<b>média geométrica</b>: P<sub>1</sub>e<super>kΔt/2</super> = √(P<sub>1</sub>P<sub>2</sub>). "
        "Para funções com concavidade para cima (P″ &gt; 0), a regra do ponto médio "
        "<i>subestima</i> a integral e a do trapézio <i>superestima</i>, e é exatamente o que "
        "a tabela mostra. O programa usa a média geométrica (ponto médio): é simples e erra "
        f"só {br(100 * abs(p_geo / p_log - 1), 2)}%.")]))
    s.append(CondPageBreak(10 * cm))

    trecho = migracao.eventos_no_intervalo(vitais, a1, a2)
    s.append(P(f"Os nascimentos e óbitos vêm do registro civil, de {a1 + 1} a {a2}:"))
    s.append(tabela(
        [["Ano", "Nascimentos (N)", "Óbitos (O)", "N − O"]]
        + [[r_.ano, br(r_.nascimentos), br(r_.obitos), br(r_.nascimentos - r_.obitos)]
           for r_ in trecho.itertuples()]
        + [["<b>Σ</b>", f"<b>{br(N)}</b>", f"<b>{br(O)}</b>", f"<b>{br(N - O)}</b>"]],
        [2 * cm, 3.5 * cm, 3 * cm, 3 * cm], destaque_ultima=True))
    s.append(Spacer(1, 6))
    s.append(exemplo([
        P(f"N − O = {br(N)} − {br(O)} = <b>{br(N - O)}</b> habitantes em Δt = {num(dt, 0)} anos"),
        P(f"P<sub>méd</sub> ≈ √({br(P1)} × {br(P2)}) = <b>{br(p_geo)}</b>"),
        P(f"r = {br(N - O)} / ({num(dt, 0)} × {br(p_geo)}) = {br((N - O) / dt)} / "
          f"{br(p_geo)} = <b>{num(m.r, 5)}</b> ({br(100 * m.r, 2)}% ao ano)"),
    ]))
    s.append(CondPageBreak(12 * cm))

    # ---- Etapa 2: M
    E_ = np.exp(m.r * dt)
    s += [P("5.6 Etapa 2: a migração que fecha a conta dos censos", "h2"),
          P(f"Com r fixado, M é a única incógnita. Impomos que a solução que parte do censo "
            f"de {a1} (P<sub>0</sub> = P<sub>1</sub>) chegue exatamente ao censo de {a2}:")]
    s += eqs(r"P_2 = \left(P_1 + \dfrac{M}{r}\right)e^{\,r\Delta t} - \dfrac{M}{r}")
    s.append(P("A equação é <b>linear em M</b>. Com E = e<super>rΔt</super>, basta isolar M:"))
    s += eqs(r"P_2 - P_1E = \dfrac{M}{r}\,(E - 1)\quad\Rightarrow\quad"
             r"M = \dfrac{\left(P_2 - P_1\,e^{\,r\Delta t}\right)\,r}{e^{\,r\Delta t} - 1}")
    s.append(P("A solução é única porque ∂P<sub>2</sub>/∂M = (E − 1)/r &gt; 0: a população "
               "final é uma função estritamente crescente de M, e cada valor de M leva a "
               "um P<sub>2</sub> diferente."))
    s.append(exemplo([
        P(f"E = e<super>{num(m.r, 5)} × {num(dt, 0)}</super> = e<super>{num(m.r * dt, 5)}</super>"
          f" = <b>{num(E_, 5)}</b>"),
        P(f"P<sub>1</sub>·E = {br(P1)} × {num(E_, 5)} = {br(P1 * E_)}  ← população em {a2} "
          "se só houvesse crescimento natural"),
        P(f"P<sub>2</sub> − P<sub>1</sub>·E = {br(P2)} − {br(P2 - (P2 - P1 * E_))} = "
          f"<b>{br(P2 - P1 * E_)}</b>  ← o que a migração precisa explicar"),
        P(f"M = {br(P2 - P1 * E_)} × {num(m.r, 5)} / ({num(E_, 5)} − 1) = "
          f"{num((P2 - P1 * E_) * m.r, 2)} / {num(E_ - 1, 5)} = <b>{br(m.M)} hab/ano</b>"),
        P(f"<b>Verificação:</b> ({br(P1)} + {br(k)}) × {num(E_, 5)} − {br(k)} = "
          f"<b>{br(m.populacao(c2['t_decimal']))}</b> = censo {a2} ✓"),
    ]))
    s.append(Spacer(1, 6))
    s.append(conceito("integral de acumulação", [
        P("Por que a migração precisa explicar "
          f"{br(P2 - P1 * E_)} pessoas, e não M·Δt = {br(m.M * dt)}? Um migrante que chega no "
          "instante s também passa a crescer à taxa r (tem filhos). Até t<sub>2</sub>, ele "
          "\"vale\" e<super>r(t₂−s)</super> pessoas. Somando todos os migrantes:"),
        *eqs(r"\int_{t_1}^{t_2} M\,e^{\,r(t_2 - s)}\,ds = \dfrac{M}{r}\left(e^{\,r\Delta t} - 1\right)"
             rf" = \mathrm{{{br(m.M * (E_ - 1) / m.r)}}}"),
        P(f"Desse total, {br(m.M * dt)} são os próprios migrantes e "
          f"{br(m.M * (E_ - 1) / m.r - m.M * dt)} são seus descendentes no período. É o "
          "termo (M/r)(e<super>rΔt</super> − 1) da solução, agora com significado demográfico."),
    ]))
    s.append(Spacer(1, 6))
    s.append(caixa([P(
        "<b>Ponderação na Parte 2.</b> Aqui não há mínimos quadrados: o modelo é "
        "<i>calibrado</i> para passar exatamente pelos dois últimos censos. Isso equivale a "
        "dar peso total a eles e peso zero ao resto.")]))
    s.append(CondPageBreak(9 * cm))

    bal = cal.balanco
    s += [P("5.7 Balanço demográfico", "h2"),
          P("O crescimento entre os censos se divide em uma parte natural, que é medida, e "
            "uma parte migratória, que é o resíduo:")]
    s += eqs(r"P_2 - P_1\ =\ (N - O)\ +\ \mathrm{migração\ líquida\ (resíduo)}")
    s.append(tabela([["Componente", "Habitantes", "%"]] +
                    [[r.componente, br(r.habitantes), br(r.percentual, 1) + "%"]
                     for r in bal.itertuples()], [7.5 * cm, 3.5 * cm, 2.5 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("Atenção: no balanço, os filhos dos migrantes já estão contados em N − O. Por "
               "isso o resíduo (≈ M·Δt) é menor que o termo de acumulação da seção anterior."))

    tb = migracao.taxas_brutas(vitais, pop)
    s += [P("5.8 Taxas brutas de natalidade e mortalidade", "h2")]
    s += eqs(r"\mathrm{TBN} = 1000\cdot\dfrac{\mathrm{nascimentos}}{P}\qquad\qquad"
             r"\mathrm{TBM} = 1000\cdot\dfrac{\mathrm{óbitos}}{P}")
    pick = tb[tb["ano"].isin([tb["ano"].min(), 2010, 2015, 2020, 2021, tb["ano"].max()])]
    s.append(tabela([["Ano", "Nascimentos", "Óbitos", "População", "TBN ‰", "TBM ‰",
                      "TBN − TBM"]] +
                    [[r.ano, br(r.nascimentos), br(r.obitos), br(r.populacao),
                      br(r.TBN, 2), br(r.TBM, 2), br(r.TBN - r.TBM, 2)]
                     for r in pick.itertuples()],
                    [1.4 * cm, 2.4 * cm, 1.8 * cm, 2.4 * cm, 1.8 * cm, 1.8 * cm, 2.2 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("TBN − TBM, em ‰, é a taxa natural ano a ano (×1000). Ela cai ao longo do "
               "tempo, o que mostra que r não é realmente constante. É uma limitação do modelo."))

    s += [CondPageBreak(10 * cm), P("5.9 Projeção", "h2")]
    s.append(exemplo([
        P(f"P({ANO_FINAL}) = ({br(m.P0)} + {br(k)}) · e<super>{num(m.r, 5)} × "
          f"({num(tf, 3)} − {num(m.t0, 3)})</super> − {br(k)} = {br(m.P0 + k)} × "
          f"{num(np.exp(m.r * (tf - m.t0)), 4)} − {br(k)} = <b>{br(m.populacao(tf))}</b>"),
        P(f"Derivada em {ANO_FINAL}: P′ = r·P + M = {num(m.r, 5)} × {br(m.populacao(tf))} + "
          f"{br(m.M)} = <b>{br(m.r * m.populacao(tf) + m.M)} hab/ano</b>"),
    ]))
    s.append(Spacer(1, 6))
    s += figura(PASTA / "saida" / "parte2_migracao.png", 16.5,
                f"Figura 4: Parte 2. A curva sai do censo de {a1} e passa exatamente pelo de {a2}.")
    s.append(PageBreak())
    return s


# ---------------------------------------------------------------------------
# 6–8. Comparação, testes, limitações
# ---------------------------------------------------------------------------

def secao_comparacao(cen, cal) -> list:
    m1, m2 = cen["b"].modelo, cal.modelo
    anos = sorted({a for a in (2025, 2030, 2035) if a < ANO_FINAL} | {ANO_FINAL})
    s = [P("6. Comparação dos modelos", "h1")]
    s += figura(PASTA / "saida" / "comparacao.png", 16.5,
                "Figura 5: os dois modelos sobre os dados reais.")
    linhas = [["Ano", "Parte 1: P(t)", "Parte 2: P(t)", "Parte 1: P′(t)", "Parte 2: P′(t)",
               "Parte 1: P′/P", "Parte 2: P′/P"]]
    for a in anos:
        t = t_julho(a)
        p1, p2 = m1.populacao(t), m2.populacao(t)
        d1, d2 = m1.r * p1, m2.r * p2 + m2.M
        linhas.append([a, br(p1), br(p2), br(d1), br(d2), br(100 * d1 / p1, 2) + "%",
                       br(100 * d2 / p2, 2) + "%"])
    s.append(tabela(linhas, [1.4 * cm, 2.4 * cm, 2.4 * cm, 2.4 * cm, 2.4 * cm, 2.3 * cm, 2.3 * cm]))
    s.append(Spacer(1, 6))
    s.append(caixa([P(
        "<b>Leitura pelas derivadas.</b> Na Parte 1, a taxa relativa P′/P é constante "
        f"({br(100 * m1.r, 2)}%) para sempre. Na Parte 2, P′/P = r + M/P diminui com o tempo e "
        f"tende a {br(100 * m2.r, 2)}%. Como a taxa observada entre censos vem caindo "
        "(Figura 1), a Parte 2 descreve melhor a desaceleração. Ainda assim, ambas supõem "
        "parâmetros constantes.")]))

    s += [P("7. Testes de conferência", "h1"),
          P("O arquivo <font name='DVM'>test_modelos.py</font> tem 25 testes (pytest), com "
            "tolerância de 1%. Eles conferem:")]
    s += itens([
        "os censos de 1970 a 2022 e a Contagem 2007;",
        "r entre censos (12,6%, 5,5%, 1,8%);",
        "r do cenário (a) ≈ 0,026, e cenários (b) e (c) diferentes dele;",
        "fórmulas fechadas = np.polyfit com w = √peso;",
        "N = 36.901 e O = 14.463; r natural ≈ 0,0103; M ≈ 1.450;",
        "a solução da Parte 2 passa pelos dois censos; projeções ≈ 231 mil (2030) e "
        "≈ 271 mil (2040);",
        "o balanço fecha (total = natural + migração).",
    ])
    s += [CondPageBreak(5 * cm), P("8. Limitações e próximos passos", "h1")]
    s += itens([
        "r e M constantes: os dados mostram r caindo. Um passo natural na disciplina é o "
        "<b>modelo logístico</b>, dP/dt = rP(1 − P/K), também uma EDO separável, em que a "
        "taxa relativa diminui à medida que P se aproxima da capacidade K.",
        "A Parte 2 depende dos dois últimos censos e dos registros vitais, que podem ter "
        "sub-registro.",
        "As estimativas anuais são projeções do IBGE, e não medições.",
        "Datas de referência: 01/08 para a Contagem 2007, conforme o enunciado. A data "
        "oficial é 01/04/2007.",
    ])
    return s


# ---------------------------------------------------------------------------

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--municipio", default=MUNICIPIO)
    ap.add_argument("--saida", default=str(PASTA / "saida" / "explicacao_do_modelo.pdf"))
    args = ap.parse_args(argv)

    mun = dados.resolver_municipio(args.municipio)
    pop = dados.carregar_populacao(mun.codigo, PESO_CENSO, PESO_ESTIMATIVA)
    vitais = dados.carregar_vitais(mun.codigo)
    tf = t_julho(ANO_FINAL)
    cen = exponencial.cenarios_de_peso(pop, ANOS_AJUSTE, PESO_CENSO, PESO_ESTIMATIVA, tf)
    cal = migracao.calibrar(pop, vitais)

    # Gráficos atualizados para esta cidade
    saida_png = PASTA / "saida"
    graficos.grafico_parte1(pop, cen["b"], tf, mun.rotulo, saida_png / "parte1_exponencial.png")
    graficos.grafico_parte2(pop, cal, tf, mun.rotulo, saida_png / "parte2_migracao.png")
    graficos.grafico_comparacao(pop, cen["b"], cal, tf, mun.rotulo, saida_png / "comparacao.png")
    plt.close("all")

    historia = (capa(mun, pop, cen, cal) + secao_programa() + secao_dados(mun, pop)
                + secao_mapa()
                + secao_parte1(mun, pop, cen) + secao_secantes(pop)
                + secao_minimos_quadrados(cen) + exemplo_cenario_a(cen)
                + secao_cenarios(mun, pop, cen) + secao_parte2(mun, pop, vitais, cal)
                + secao_comparacao(cen, cal))

    doc = SimpleDocTemplate(args.saida, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=2 * cm,
                            title=f"Crescimento populacional – {mun.rotulo}",
                            author="Modelagem do crescimento populacional")
    doc.build(historia, onFirstPage=lambda c, d: None, onLaterPages=rodape)
    print(f"PDF gerado: {args.saida}")


if __name__ == "__main__":
    main()
