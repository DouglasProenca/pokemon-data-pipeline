
from datetime import date

import plotly.express as px
import plotly.io as pio
import plotly.graph_objects as go
import streamlit as st
from pathlib import Path
import duckdb

from dashboard.database import conectar, obter_periodo
from dashboard.finish_policy import ACABAMENTO_PREFERENCIAL_CTE
from dashboard.components import (
    exibir_produtos,
    moeda_brl,
    moeda_usd,
)
from dashboard.queries import (
    consultar_ranking_valorizacao,
    consultar_evolucao_selados_vs_cartas,
    consultar_indice_colecoes,
    consultar_concentracao_raridade,
    consultar_risco_retorno,
)


st.set_page_config(
    page_title="Pokémon TCG Analytics",
    page_icon="🃏",
    layout="wide",
    initial_sidebar_state="expanded",
)

pio.templates.default = "plotly_white"

def renderizar_carteiras(group_id, data_inicio, data_fim):
    st.header("Comparação das carteiras")
    st.caption(
        "Simulação com capital inicial de R$ 1.000,00, "
        "taxa de venda de 15% e avaliação pelo valor de liquidação."
    )

    if group_id != 24380:
        st.info(
            "A simulação de carteiras atualmente está disponível "
            "somente para a coleção Mega Evolution (MEG)."
        )
        return

    raiz = Path(__file__).resolve().parents[1]

    arquivo = (
        raiz
        / "data"
        / "gold"
        / "portfolios"
        / "group_id=24380"
        / "carteira.parquet"
    )

    if not arquivo.exists():
        st.warning("Arquivo de simulação não encontrado.")
        return

    try:
        df = duckdb.sql(
            """
            SELECT
                data,
                group_id,
                carteira,
                valor_brl,
                retorno_acumulado,
                taxa_venda
            FROM read_parquet(?, hive_partitioning = false)
            WHERE group_id = 24380
              AND data BETWEEN ? AND ?
            ORDER BY data, carteira
            """,
            params=[str(arquivo), data_inicio, data_fim],
        ).df()

    except Exception as erro:
        st.error(f"Erro ao carregar as carteiras: {erro}")
        return

    if df.empty:
        st.info("Não existem resultados de carteiras nesse período.")
        return

    esperadas = {
        "selado", "cesta_raras", "propria", "dolar", "cdi"
    }

    encontradas = set(df["carteira"].unique())

    if encontradas != esperadas:
        st.error("O arquivo não contém todas as cinco estratégias.")
        return

    if df.duplicated(["data", "group_id", "carteira"]).any():
        st.error("Foram encontrados registros duplicados.")
        return

    nomes = {
        "selado": "Selado",
        "cesta_raras": "Cesta de raras",
        "propria": "Carteira própria",
        "dolar": "Dólar",
        "cdi": "CDI",
    }

    df["estrategia"] = df["carteira"].map(nomes)

    df = df.sort_values(["carteira", "data"])

    df["drawdown_pct"] = (
        df["valor_brl"]
        / df.groupby("carteira")["valor_brl"].cummax()
        - 1
    ) * 100

    finais = (
        df.sort_values("data")
        .groupby("carteira")
        .tail(1)
        .copy()
    )

    drawdowns = (
        df.groupby("carteira")["drawdown_pct"]
        .min()
    )

    finais["drawdown_maximo_pct"] = (
        finais["carteira"].map(drawdowns)
    )

    finais = finais.sort_values(
        "retorno_acumulado",
        ascending=False,
    )

    # Indicadores principais
    st.subheader("Patrimônio final por estratégia")

    colunas = st.columns(5)

    for coluna, (_, item) in zip(
        colunas,
        finais.iterrows(),
    ):
        with coluna:
            st.metric(
                item["estrategia"],
                moeda_brl(item["valor_brl"]),
                f"{item['retorno_acumulado']:.2%}",
            )

    st.divider()

    # Evolução patrimonial
    st.subheader("Evolução do patrimônio")

    fig_patrimonio = px.line(
        df,
        x="data",
        y="valor_brl",
        color="estrategia",
        markers=True,
        labels={
            "data": "Data",
            "valor_brl": "Patrimônio (R$)",
            "estrategia": "Estratégia",
        },
    )

    fig_patrimonio.update_layout(
        template="plotly_dark",
        height=400,
        hovermode="x unified",
        margin={"t": 30, "r": 20, "b": 40, "l": 60},
    )

    st.plotly_chart(
        fig_patrimonio,
        width="stretch",
    )

    st.divider()

    # Retorno acumulado
    esquerda, direita = st.columns(2)

    with esquerda:
        st.subheader("Rentabilidade acumulada")

        fig_retorno = px.line(
            df,
            x="data",
            y="retorno_acumulado",
            color="estrategia",
            markers=True,
            labels={
                "data": "Data",
                "retorno_acumulado": "Retorno",
                "estrategia": "Estratégia",
            },
        )

        fig_retorno.update_layout(
            template="plotly_dark",
            height=330,
            yaxis_title="Retorno (%)",
            margin={"t": 30, "r": 15, "b": 40, "l": 50},
        )

        fig_retorno.update_yaxes(ticksuffix="%")
        fig_retorno.update_traces(
            hovertemplate="%{y:.2f}%<extra>%{fullData.name}</extra>"
        )

        # Os dados de origem estão em fração; converter para percentual.
        for trace in fig_retorno.data:
            trace.y = [valor * 100 for valor in trace.y]

        st.plotly_chart(
            fig_retorno,
            width="stretch",
        )

    with direita:
        st.subheader("Drawdown das carteiras")

        fig_drawdown = px.line(
            df,
            x="data",
            y="drawdown_pct",
            color="estrategia",
            markers=True,
            labels={
                "data": "Data",
                "drawdown_pct": "Drawdown (%)",
                "estrategia": "Estratégia",
            },
        )

        fig_drawdown.update_layout(
            template="plotly_dark",
            height=330,
            margin={"t": 30, "r": 15, "b": 40, "l": 50},
        )

        fig_drawdown.update_yaxes(ticksuffix="%")

        st.plotly_chart(
            fig_drawdown,
            width="stretch",
        )

    st.divider()

    # Tabela de resultados
    st.subheader("Resumo comparativo")

    tabela = [
        {
            "Estratégia": item["estrategia"],
            "Patrimônio": moeda_brl(item["valor_brl"]),
            "Retorno": f"{item['retorno_acumulado']:.2%}",
            "Drawdown máx.": f"{item['drawdown_maximo_pct']:.2f}%",
            "Taxa": f"{item['taxa_venda']:.0%}",
        }
        for _, item in finais.iterrows()
    ]

    st.dataframe(
        tabela,
        hide_index=True,
        width="stretch",
    )

    st.caption(
        f"Período: {df['data'].min():%d/%m/%Y} até "
        f"{df['data'].max():%d/%m/%Y}. "
        "Os valores representam a liquidação das posições, "
        "já considerando a taxa de venda. O drawdown é medido "
        "sobre o pico de patrimônio observado na série."
    )

def obter_catalogo(conn):
    return conn.execute("""
        SELECT
            group_id,
            sigla,
            nome,
            serie
        FROM dim_colecao
        ORDER BY sigla
    """).fetchall()



def adicionar_serie_em_segmentos(
    figura,
    observacoes,
    campo,
    nome,
    cor,
    dash="solid",
    simbolo="circle",
    mostrar_valores=False,
):
    """Mostra todos os pontos observados e conecta apenas dias consecutivos."""
    validos = sorted(
        (
            linha["data"],
            float(linha[campo]),
            linha,
        )
        for linha in observacoes
        if linha.get(campo) is not None
    )

    if not validos:
        return

    # Traços de linha independentes: um segmento por par de dias consecutivos.
    x_linhas = []
    y_linhas = []
    for anterior, atual in zip(validos, validos[1:]):
        data_anterior, valor_anterior, _ = anterior
        data_atual, valor_atual, _ = atual
        if (data_atual - data_anterior).days == 1:
            x_linhas.extend([data_anterior, data_atual, None])
            y_linhas.extend([valor_anterior, valor_atual, None])

    if x_linhas:
        figura.add_trace(go.Scatter(
            x=x_linhas,
            y=y_linhas,
            mode="lines",
            name=f"{nome} — trechos observados",
            legendgroup=nome,
            showlegend=False,
            connectgaps=False,
            line={"color": cor, "width": 3, "dash": dash},
            hoverinfo="skip",
        ))

    # Marcadores em todas as datas, inclusive observações isoladas.
    customdata = None
    hovertemplate = (
        "Data: %{x|%d/%m/%Y}<br>"
        f"{nome}: " + "%{y:.2f}<extra></extra>"
    )
    if mostrar_valores:
        customdata = [
            [item[2].get("valor_brl"), item[2].get("valor_usd")]
            for item in validos
        ]
        hovertemplate = (
            "Data: %{x|%d/%m/%Y}<br>"
            f"{nome}: " + "%{y:.2f}<br>"
            "Valor da cesta (R$): %{customdata[0]:,.2f}<br>"
            "Valor da cesta (US$): %{customdata[1]:,.2f}<extra></extra>"
        )

    figura.add_trace(go.Scatter(
        x=[item[0] for item in validos],
        y=[item[1] for item in validos],
        customdata=customdata,
        mode="markers",
        name=nome,
        legendgroup=nome,
        showlegend=True,
        connectgaps=False,
        marker={"color": cor, "size": 10, "symbol": simbolo},
        hovertemplate=hovertemplate,
    ))

def exibir_ranking(coluna, dados, titulo, cor):
    with coluna:
        st.subheader(titulo)

        if not dados:
            st.info("Não há resultados para os filtros selecionados.")
            return

        grafico = px.bar(
            dados,
            x="retorno_total_pct",
            y="nome",
            color_discrete_sequence=[cor],
            orientation="h",
            hover_data=[
                "acabamento",
                "preco_usd_inicial",
                "preco_usd_final",
                "preco_brl_inicial",
                "preco_brl_final",
                "efeito_carta_brl",
                "efeito_dolar_brl",
                "efeito_interacao_brl",
            ],
            labels={
                "retorno_total_pct": "Retorno em BRL (%)",
                "nome": "Produto",
                "acabamento": "Acabamento",
                "preco_usd_inicial": "Preço inicial (USD)",
                "preco_usd_final": "Preço final (USD)",
                "preco_brl_inicial": "Preço inicial (BRL)",
                "preco_brl_final": "Preço final (BRL)",
                "efeito_carta_brl": "Efeito carta (BRL)",
                "efeito_dolar_brl": "Efeito dólar (BRL)",
                "efeito_interacao_brl": "Interação (BRL)",
            },
        )

        grafico.update_layout(
            height=520,
            yaxis={"categoryorder": "total ascending"},
            xaxis_title="Variação percentual",
            yaxis_title="",
        )

        st.plotly_chart(
            grafico,
            width="stretch",
        )

        tabela = []

        for item in dados:
            tabela.append({
                "Produto": item["nome"],
                "Acabamento": item["acabamento"],
                "Retorno BRL (%)": round(
                    item["retorno_total_pct"], 2
                ),
                "Retorno USD (%)": round(
                    item["retorno_usd_pct"], 2
                ),
                "Efeito carta (R$)": round(
                    item["efeito_carta_brl"], 2
                ),
                "Efeito dólar (R$)": round(
                    item["efeito_dolar_brl"], 2
                ),
                "Interação (R$)": round(
                    item["efeito_interacao_brl"], 2
                ),
            })

        with st.expander("Detalhar decomposição do retorno"):
            st.dataframe(
                tabela,
                hide_index=True,
                width="stretch",
            )



def consultar_top_cartas_concentracao(
    conn, group_id, data_referencia, acabamento="Preferencial", limite=12
):
    """Retorna as cartas de maior valor, uma variante preferencial por carta."""
    sql = f"""
        WITH {ACABAMENTO_PREFERENCIAL_CTE},
        historico AS (
            SELECT
                d.group_id,
                d.product_id,
                d.nome,
                d.raridade,
                d.image_url,
                d.url,
                f.acabamento,
                f.data,
                f.market_price_usd,
                f.market_price_brl,
                ROW_NUMBER() OVER (
                    PARTITION BY d.group_id, d.product_id
                    ORDER BY f.data DESC
                ) AS rn
            FROM fato_preco_diario f
            INNER JOIN dim_produto d
                ON d.produto_sk = f.produto_sk
            LEFT JOIN acabamento_preferencial ap
                ON ap.group_id = f.group_id
               AND ap.product_id = f.product_id
            WHERE f.group_id = ?
              AND d.tipo_produto = 'carta'
              AND f.data <= ?
              AND f.market_price_brl IS NOT NULL
              AND (
                  (? = 'Preferencial' AND f.acabamento = ap.acabamento)
                  OR
                  (? <> 'Preferencial' AND f.acabamento = ?)
              )
        ),
        ultimos AS (
            SELECT *
            FROM historico
            WHERE rn = 1
        ),
        ranking AS (
            SELECT
                *,
                SUM(market_price_brl) OVER (
                    ORDER BY market_price_brl DESC, product_id
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) / NULLIF(SUM(market_price_brl) OVER (), 0) * 100
                    AS participacao_acumulada_pct,
                market_price_brl / NULLIF(SUM(market_price_brl) OVER (), 0) * 100
                    AS participacao_individual_pct
            FROM ultimos
        )
        SELECT
            product_id,
            nome,
            raridade,
            image_url,
            url,
            acabamento,
            data,
            market_price_usd,
            market_price_brl,
            participacao_individual_pct,
            participacao_acumulada_pct
        FROM ranking
        ORDER BY market_price_brl DESC, product_id
        LIMIT ?
    """
    cursor = conn.execute(
        sql,
        [group_id, data_referencia, acabamento, acabamento, acabamento, limite],
    )
    colunas = [item[0] for item in cursor.description]
    return [dict(zip(colunas, linha)) for linha in cursor.fetchall()]


def renderizar():
    try:
        conn = conectar()
    except Exception as erro:
        st.error(f"Não foi possível abrir a Gold: {erro}")
        st.stop()

    try:
        catalogo = obter_catalogo(conn)
        periodo_minimo, periodo_maximo = obter_periodo(conn)

        mapa_colecoes = {
            f"{sigla} — {nome} ({serie})": group_id
            for group_id, sigla, nome, serie in catalogo
        }

        opcoes_colecoes = list(mapa_colecoes.keys())

        indice_meg = next(
            (
                i for i, opcao in enumerate(opcoes_colecoes)
                if opcao.startswith("MEG —")
            ),
            0,
        )

        st.sidebar.title("Filtros")

        colecao_selecionada = st.sidebar.selectbox(
            "Coleção principal",
            options=opcoes_colecoes,
            index=indice_meg,
        )

        group_id = mapa_colecoes[colecao_selecionada]

        periodo = st.sidebar.date_input(
            "Período de análise",
            value=(periodo_minimo, periodo_maximo),
            min_value=periodo_minimo,
            max_value=periodo_maximo,
            format="DD/MM/YYYY",
        )

        if not isinstance(periodo, tuple) or len(periodo) != 2:
            st.warning("Selecione uma data inicial e uma data final.")
            st.stop()

        data_inicio, data_fim = periodo

        if data_inicio > data_fim:
            st.error("A data inicial não pode ser posterior à data final.")
            st.stop()

        acabamento_agregado = st.sidebar.selectbox(
            "Acabamento dos indicadores agregados",
            options=[
                "Preferencial",
                "Normal",
                "Holofoil",
                "Reverse Holofoil",
            ],
            index=0,
            help=(
                "Preferencial seleciona uma variante por carta: "
                "Normal, depois Holofoil e depois Reverse Holofoil. "
                "A seleção é estável durante o histórico."
            ),
        )

        acabamento_risco = st.sidebar.selectbox(
            "Acabamento do painel de risco",
            options=[
                "Todos",
                "Normal",
                "Holofoil",
                "Reverse Holofoil",
            ],
            index=0,
        )

        resumo = conn.execute("""
            SELECT
                COUNT(DISTINCT product_id),
                COUNT(*),
                MAX(data)
            FROM fato_preco_diario
            WHERE group_id = ?
        """, [group_id]).fetchone()

        total_produtos, total_precos, ultima_data = resumo

        st.title("🃏 Pokémon TCG Analytics")
        st.caption(
            "Análise de preços, valorização, câmbio e risco "
            "com dados da camada Gold."
        )

        k1, k2, k3, k4 = st.columns(4)

        k1.metric("Produtos com histórico de preços", f"{total_produtos:,}")
        k2.metric("Observações de preços", f"{total_precos:,}")
        k3.metric("Última data disponível", ultima_data.strftime("%d/%m/%Y"))
        k4.metric("Coleções integradas", len(catalogo))

        st.divider()

        abas = st.tabs([
            "1. Valorização",
            "2. Selados x cartas",
            "3. Coleções",
            "4. Raridade",
            "5. Risco x retorno",
            "6. Carteiras",
        ])

        # -------------------------------------------------------
        # PAINEL 1 — VALORIZAÇÃO
        # -------------------------------------------------------
        with abas[0]:
            st.header("Ranking de valorização")
            st.caption(
                f"Coleção: {colecao_selecionada} | "
                f"Preço inicial mínimo: US$ 1,00 | "
                f"Período: {data_inicio:%d/%m/%Y} a {data_fim:%d/%m/%Y}"
            )

            maiores, menores = consultar_ranking_valorizacao(
                conn,
                group_id,
                data_inicio,
                data_fim,
                preco_minimo_usd=1.0,
                limite=10,
            )

            alta, baixa = st.columns(2)

            exibir_ranking(
                alta,
                maiores,
                "Top 10 maiores altas",
                "#16A34A",
            )

            exibir_ranking(
                baixa,
                menores,
                "Top 10 maiores quedas",
                "#DC2626",
            )

            st.divider()

            exibir_produtos(
                maiores,
                "Produtos em destaque — maiores altas",
                limite=3,
            )

            exibir_produtos(
                menores,
                "Produtos em destaque — maiores quedas",
                limite=3,
            )

        # -------------------------------------------------------
        # PAINEL 2 — SELADOS VS CARTAS
        # -------------------------------------------------------
        with abas[1]:
            st.header("Produtos selados versus cartas")

            evolucao = consultar_evolucao_selados_vs_cartas(
                conn,
                group_id,
                data_inicio,
                data_fim,
                acabamento_agregado,
            )

            if not evolucao:
                st.info("Não existem dados nesse período.")
            else:
                fig = go.Figure()

                # Marcadores são desenhados separadamente dos trechos de linha.
                # Assim, as três datas observadas continuam visíveis mesmo
                # quando existe um intervalo sem coleta entre elas.
                adicionar_serie_em_segmentos(
                    fig,
                    evolucao,
                    "indice_selados",
                    "Média dos selados",
                    "#636EFA",
                )
                adicionar_serie_em_segmentos(
                    fig,
                    evolucao,
                    "indice_cartas",
                    "Cartas Double Rare ou superior",
                    "#EF553B",
                )

                fig.update_layout(
                    title="Evolução dos índices — base 100",
                    xaxis_title="Data",
                    yaxis_title="Índice",
                    hovermode="closest",
                    template="plotly_dark",
                    showlegend=True,
                    legend={
                        "orientation": "h",
                        "yanchor": "bottom",
                        "y": 1.02,
                        "xanchor": "left",
                        "x": 0,
                    },
                    margin={"t": 62, "r": 18, "b": 42, "l": 52},
                    height=300,
                )
                fig.update_xaxes(
                    type="date",
                    range=[data_inicio, data_fim],
                    tickformat="%d/%m",
                    nticks=8,
                )

                st.plotly_chart(
                    fig,
                    width="stretch",
                )

                st.info(
                    f"Foram encontradas {len(evolucao)} datas com observações "
                    f"no período de {data_inicio:%d/%m/%Y} a {data_fim:%d/%m/%Y}. "
                    "Os pontos representam somente datas efetivamente coletadas. "
                    "Trechos são conectados apenas quando as observações são "
                    "de dias consecutivos; intervalos sem coleta permanecem vazios."
                )

                ultimo_selados = next(
                    (
                        linha for linha in reversed(evolucao)
                        if linha["indice_selados"] is not None
                    ),
                    None,
                )
                ultima_carta = next(
                    (
                        linha for linha in reversed(evolucao)
                        if linha["indice_cartas"] is not None
                    ),
                    None,
                )

                c1, c2 = st.columns(2)

                with c1:
                    if ultimo_selados:
                        st.metric(
                            "Índice dos selados",
                            f"{ultimo_selados['indice_selados']:.2f}",
                        )
                        st.caption(
                            "Média do preço de mercado dos produtos selados. "
                            f"Última observação: {ultimo_selados['data']:%d/%m/%Y}."
                        )
                        if ultimo_selados["valor_medio_brl"] is not None:
                            st.write(
                                f"Valor médio: "
                                f"{moeda_brl(ultimo_selados['valor_medio_brl'])}"
                            )
                            st.write(
                                f"Valor médio em dólar: "
                                f"{moeda_usd(ultimo_selados['valor_medio_usd'])}"
                            )
                    else:
                        st.metric("Índice dos selados", "—")
                        st.caption("Sem observações de selados no período.")

                with c2:
                    if ultima_carta:
                        st.metric(
                            "Índice das cartas",
                            f"{ultima_carta['indice_cartas']:.2f}",
                        )
                        st.caption(
                            "Soma de uma variante por carta Double Rare ou superior. "
                            f"Última observação: {ultima_carta['data']:%d/%m/%Y}."
                        )
                        if ultima_carta["valor_total_brl"] is not None:
                            st.write(
                                f"Valor total: "
                                f"{moeda_brl(ultima_carta['valor_total_brl'])}"
                            )
                            st.write(
                                f"Valor total em dólar: "
                                f"{moeda_usd(ultima_carta['valor_total_usd'])}"
                            )
                    else:
                        st.metric("Índice das cartas", "—")
                        st.caption("Sem observações de cartas no período.")

                st.caption(
                    "Índice base 100: cada série começa em 100 na sua "
                    "primeira data disponível dentro do período selecionado. "
                    "Os índices não representam comparação direta entre "
                    "os valores absolutos das duas cestas."
                )

                st.subheader("Histórico dos selados")
                historico_selados = [
                    {
                        "Data": linha["data"].strftime("%d/%m/%Y"),
                        "Média (R$)": moeda_brl(linha["valor_medio_brl"]),
                        "Média (US$)": moeda_usd(linha["valor_medio_usd"]),
                        "Índice": round(linha["indice_selados"], 2),
                    }
                    for linha in evolucao
                    if linha["indice_selados"] is not None
                ]
                st.dataframe(
                    historico_selados,
                    hide_index=True,
                    width="stretch",
                    height=min(190, 38 * (len(historico_selados) + 1)),
                )

                st.subheader("Histórico das cartas Double Rare ou superior")
                historico_cartas = [
                    {
                        "Data": linha["data"].strftime("%d/%m/%Y"),
                        "Cartas": linha["quantidade_cartas"],
                        "Soma (R$)": moeda_brl(linha["valor_total_brl"]),
                        "Soma (US$)": moeda_usd(linha["valor_total_usd"]),
                        "Índice": round(linha["indice_cartas"], 2),
                    }
                    for linha in evolucao
                    if linha["indice_cartas"] is not None
                ]
                st.dataframe(
                    historico_cartas,
                    hide_index=True,
                    width="stretch",
                    height=min(190, 38 * (len(historico_cartas) + 1)),
                )

        # -------------------------------------------------------
        # PAINEL 3 — ÍNDICE DAS COLEÇÕES
        # -------------------------------------------------------
        with abas[2]:
            st.header("Comparação entre coleções da turma")
            st.caption(
                "Valor de uma unidade de cada carta por coleção, "
                "comparado ao índice da PTAX."
            )

            indice = consultar_indice_colecoes(
                conn,
                data_inicio,
                data_fim,
                acabamento_agregado,
            )

            if not indice:
                st.info("Não existem dados disponíveis nesse período.")
            else:
                fig = go.Figure()

                por_colecao = {}

                for linha in indice:
                    por_colecao.setdefault(
                        linha["sigla"], []
                    ).append(linha)

                paleta = {
                    "ASC": "#636EFA",
                    "BLK": "#EF553B",
                    "DRI": "#00CC96",
                    "MEG": "#AB63FA",
                }

                for sigla, linhas in por_colecao.items():
                    linhas.sort(key=lambda x: x["data"])
                    cor = paleta.get(sigla, "#FFA15A")

                    adicionar_serie_em_segmentos(
                        fig,
                        linhas,
                        "indice_colecao",
                        f"{sigla} — Coleção",
                        cor,
                        dash="solid",
                        simbolo="circle",
                        mostrar_valores=True,
                    )

                    adicionar_serie_em_segmentos(
                        fig,
                        linhas,
                        "indice_ptax",
                        f"{sigla} — PTAX (base da coleção)",
                        cor,
                        dash="dash",
                        simbolo="circle-open",
                    )

                fig.update_layout(
                    title="Índice de valor das coleções e PTAX — base 100",
                    xaxis_title="Data",
                    yaxis_title="Índice",
                    hovermode="closest",
                    template="plotly_dark",
                    showlegend=True,
                    legend={
                        "orientation": "h",
                        "yanchor": "top",
                        "y": -0.18,
                        "xanchor": "left",
                        "x": 0,
                        "font": {"size": 9},
                        "title": {"text": "Coleção (linha contínua) / PTAX (tracejada)"},
                    },
                    margin={"t": 48, "r": 14, "b": 100, "l": 52},
                    height=350,
                )
                fig.update_xaxes(
                    type="date",
                    range=[data_inicio, data_fim],
                    tickformat="%d/%m",
                    nticks=7,
                )

                st.plotly_chart(
                    fig,
                    width="stretch",
                )

                st.caption(
                    "Cada coleção e sua série PTAX são normalizadas "
                    "na primeira data disponível daquela coleção. "
                    "Os históricos têm períodos diferentes."
                )

                st.caption(
                    "Passe o cursor sobre os pontos do gráfico para consultar "
                    "o valor da cesta em reais e dólares, além do índice. "
                    "As linhas são conectadas somente entre datas consecutivas."
                )

                resumo_colecoes = []
                for sigla, linhas in sorted(por_colecao.items()):
                    linhas_ordenadas = sorted(linhas, key=lambda item: item["data"])
                    ultima = linhas_ordenadas[-1]
                    resumo_colecoes.append({
                        "Coleção": sigla,
                        "Série": ultima["serie"],
                        "Última data": ultima["data"].strftime("%d/%m/%Y"),
                        "Cartas": ultima["quantidade_cartas"],
                    })

                st.subheader("Resumo por coleção")
                st.dataframe(
                    resumo_colecoes,
                    hide_index=True,
                    width="stretch",
                    height=190,
                )

                with st.expander("Consultar histórico detalhado por coleção"):
                    for sigla, linhas in sorted(por_colecao.items()):
                        linhas_ordenadas = sorted(
                            linhas,
                            key=lambda item: item["data"],
                        )
                        serie = linhas_ordenadas[0]["serie"]
                        st.markdown(f"**{sigla} — {serie}**")
                        detalhe = [
                            {
                                "Data": r["data"].strftime("%d/%m/%Y"),
                                "Cartas": r["quantidade_cartas"],
                                "Valor (R$)": moeda_brl(r["valor_brl"]),
                                "Valor (US$)": moeda_usd(r["valor_usd"]),
                            }
                            for r in linhas_ordenadas
                        ]
                        st.dataframe(
                            detalhe,
                            hide_index=True,
                            width="stretch",
                            height=min(240, 38 * (len(detalhe) + 1)),
                        )

        # -------------------------------------------------------
        # PAINEL 4 — CONCENTRAÇÃO
        # -------------------------------------------------------
        with abas[3]:
            st.header("Concentração de valor por raridade")
            st.caption(
                "Uma variante preferencial por carta, com o último preço "
                "observado até a data final selecionada."
            )

            concentracao = consultar_concentracao_raridade(
                conn,
                group_id,
                data_fim,
                acabamento_agregado,
            )

            raridades = concentracao["por_raridade"]

            if not raridades:
                st.info("Não existem preços disponíveis para essa análise.")
            else:
                k1, k2 = st.columns(2)
                k1.metric(
                    "Cartas para alcançar 80%",
                    concentracao["quantidade_itens_80"],
                )
                k2.metric(
                    "Valor total da coleção",
                    moeda_brl(concentracao["valor_total_brl"]),
                )

                st.info(
                    f"As {concentracao['quantidade_itens_80']} cartas de maior valor "
                    "representam pelo menos 80% do valor considerado na coleção. "
                    "Cada carta é contada uma única vez, conforme a política "
                    "de acabamento preferencial."
                )

                # Barras horizontais: nomes de raridade ficam legíveis e os
                # percentuais são apresentados diretamente em cada barra.
                dados_grafico = sorted(
                    raridades,
                    key=lambda item: item["participacao_pct"],
                )
                fig = px.bar(
                    dados_grafico,
                    x="participacao_pct",
                    y="raridade",
                    orientation="h",
                    color="participacao_pct",
                    color_continuous_scale="Blues",
                    text="participacao_pct",
                    hover_data={
                        "quantidade_cartas": True,
                        "valor_brl": ":,.2f",
                        "valor_usd": ":,.2f",
                        "participacao_pct": ":.2f",
                    },
                    labels={
                        "raridade": "Raridade",
                        "participacao_pct": "Participação no valor total (%)",
                        "quantidade_cartas": "Quantidade de cartas",
                        "valor_brl": "Valor em BRL",
                        "valor_usd": "Valor em USD",
                    },
                    title="Participação de cada raridade no valor total",
                )
                fig.update_traces(
                    texttemplate="%{x:.2f}%",
                    textposition="outside",
                    cliponaxis=False,
                )
                fig.update_layout(
                    height=max(390, 42 * len(raridades) + 100),
                    xaxis_title="Participação no valor total (%)",
                    yaxis_title="",
                    showlegend=False,
                    coloraxis_showscale=False,
                    margin={"l": 10, "r": 70, "t": 60, "b": 45},
                )
                st.plotly_chart(fig, width="stretch")

                st.dataframe(
                    [
                        {
                            "Raridade": item["raridade"],
                            "Cartas": item["quantidade_cartas"],
                            "Valor BRL": moeda_brl(item["valor_brl"]),
                            "Valor USD": moeda_usd(item["valor_usd"]),
                            "Participação": f"{item['participacao_pct']:.2f}%",
                        }
                        for item in raridades
                    ],
                    hide_index=True,
                    width="stretch",
                )

                # A lista detalhada é recolhida para não alongar a aba por padrão.
                quantidade_80 = concentracao["quantidade_itens_80"]
                with st.expander(
                    f"Ver as {quantidade_80} cartas necessárias para alcançar 80%"
                ):
                    top_cartas = consultar_top_cartas_concentracao(
                        conn,
                        group_id,
                        data_fim,
                        acabamento=acabamento_agregado,
                        limite=quantidade_80,
                    )

                    if not top_cartas:
                        st.info("Não foram encontradas cartas para detalhamento.")
                    else:
                        st.caption(
                            "Ordenadas pelo último preço de mercado disponível "
                            "até a data selecionada. A participação acumulada "
                            "mostra quanto do valor total já foi concentrado."
                        )

                        for inicio in range(0, len(top_cartas), 3):
                            colunas = st.columns(3)
                            for coluna, carta in zip(
                                colunas,
                                top_cartas[inicio:inicio + 3],
                            ):
                                with coluna:
                                    with st.container(border=True):
                                        if carta.get("image_url"):
                                            try:
                                                st.image(
                                                    carta["image_url"],
                                                    width=150,
                                                )
                                            except Exception:
                                                st.caption("Imagem indisponível")
                                        st.markdown(f"**{carta['nome']}**")
                                        st.caption(
                                            f"{carta.get('raridade') or 'Raridade não informada'} "
                                            f"· {carta['acabamento']}"
                                        )
                                        st.write(
                                            f"**{moeda_brl(carta['market_price_brl'])}**"
                                        )
                                        st.caption(
                                            f"{moeda_usd(carta['market_price_usd'])}"
                                        )
                                        st.caption(
                                            "Participação individual: "
                                            f"{carta['participacao_individual_pct']:.2f}%"
                                        )
                                        st.caption(
                                            "Participação acumulada: "
                                            f"{carta['participacao_acumulada_pct']:.2f}%"
                                        )
                                        if carta.get("url"):
                                            st.markdown(
                                                f"[Ver produto no TCGPlayer]({carta['url']})"
                                            )

                st.caption(
                    "A seleção de variante é feita uma vez por carta, "
                    "usando a política de acabamento preferencial. "
                    "O ranking considera o último preço observado até a data final."
                )

        # -------------------------------------------------------
        # PAINEL 5 — RISCO E RETORNO
        # -------------------------------------------------------
        with abas[4]:
            st.header("Risco versus retorno")
            st.caption(
                "Análise conjunta das coleções integradas. "
                "A coleção principal selecionada na lateral não restringe este painel."
            )
            st.caption(
                "São consideradas variantes com preço inicial estritamente acima de "
                "US$ 5,00 e pelo menos duas variações entre observações de dias consecutivos. "
                "Cada acabamento é tratado como um ativo independente."
            )

            risco = consultar_risco_retorno(
                conn,
                data_inicio,
                data_fim,
                preco_minimo_usd=5.0,
                acabamento=acabamento_risco,
            )

            # Inclui também coleções sem variantes elegíveis, para deixar
            # explícito o universo analisado e evitar omissões na comparação.
            contagem_por_colecao = {
                sigla: 0
                for _, sigla, _, _ in catalogo
            }
            for item in risco:
                contagem_por_colecao[item["sigla"]] = (
                    contagem_por_colecao.get(item["sigla"], 0) + 1
                )

            elegibilidade = [
                {
                    "Coleção": sigla,
                    "Variantes elegíveis": quantidade,
                }
                for sigla, quantidade in sorted(contagem_por_colecao.items())
            ]

            total_colecoes_com_dados = sum(
                quantidade > 0
                for quantidade in contagem_por_colecao.values()
            )

            melhor_retorno = max(
                (item["retorno_acumulado_pct"] for item in risco),
                default=None,
            )

            m1, m2, m3 = st.columns(3)
            m1.metric("Variantes elegíveis", len(risco))
            m2.metric(
                "Coleções com variantes",
                f"{total_colecoes_com_dados}/{len(catalogo)}",
            )
            m3.metric(
                "Maior retorno acumulado",
                f"{melhor_retorno:.2f}%" if melhor_retorno is not None else "—",
            )

            st.subheader("Variantes elegíveis por coleção")
            fig_contagem = px.bar(
                elegibilidade,
                x="Coleção",
                y="Variantes elegíveis",
                text="Variantes elegíveis",
                color="Coleção",
                title="Quantidade de variantes que atendem aos critérios",
            )
            fig_contagem.update_traces(textposition="outside")
            fig_contagem.update_layout(
                template="plotly_dark",
                height=230,
                showlegend=False,
                yaxis_title="Quantidade de variantes",
                xaxis_title="Coleção",
                margin={"t": 55, "r": 20, "b": 35, "l": 45},
            )
            fig.update_xaxes(
                categoryorder="array",
                categoryarray=["ASC", "BLK", "DRI", "MEG"],
            )
            st.plotly_chart(fig_contagem, width="stretch")

            st.caption(
                "Coleções sem variantes elegíveis permanecem no gráfico com valor zero. "
                "Isso pode ocorrer quando o histórico ainda não contém observações "
                "consecutivas suficientes ou quando nenhuma variante atende ao limite de preço."
            )

            if not risco:
                st.warning(
                    "Não existem variantes elegíveis no período e acabamento selecionados. "
                    "É necessário ter preço inicial acima de US$ 5 e pelo menos duas "
                    "variações entre observações de dias consecutivos."
                )
            else:
  
                fig = px.scatter(
                    risco,
                    x="volatilidade_diaria_pct",
                    y="retorno_acumulado_pct",
                    color="sigla",
                    symbol="acabamento",
                    hover_name="nome",
                    hover_data={
                        "raridade": True,
                        "acabamento": True,
                        "preco_usd_inicial": ":,.2f",
                        "preco_brl_inicial": ":,.2f",
                        "preco_brl_final": ":,.2f",
                        "quantidade_retornos": True,
                    },
                    labels={
                        "volatilidade_diaria_pct": "Volatilidade diária (%)",
                        "retorno_acumulado_pct": "Retorno acumulado (%)",
                        "sigla": "Coleção",
                        "acabamento": "Acabamento",
                        "preco_usd_inicial": "Preço inicial (US$)",
                        "preco_brl_inicial": "Preço inicial (R$)",
                        "preco_brl_final": "Preço final (R$)",
                        "quantidade_retornos": "Retornos diários observados",
                        "raridade": "Raridade",
                    },
                    title="Risco versus retorno por carta e acabamento",
                )

                fig.update_traces(
                    marker={"size": 9, "opacity": 0.82},
                )
                fig.add_hline(
                    y=0,
                    line_dash="dash",
                    line_color="gray",
                )
                fig.add_vline(
                    x=0,
                    line_dash="dash",
                    line_color="gray",
                )
                fig.update_layout(
                    template="plotly_dark",
                    height=390,
                    xaxis_title="Volatilidade diária (%)",
                    yaxis_title="Retorno acumulado (%)",
                    hovermode="closest",
                    legend={
                        "orientation": "h",
                        "yanchor": "bottom",
                        "y": 1.02,
                        "xanchor": "left",
                        "x": 0,
                        "font": {"size": 10},
                    },
                    margin={"t": 65, "r": 20, "b": 45, "l": 55},
                )
                st.plotly_chart(
                    fig,
                    width="stretch",
                )

                st.info(
                    "Metodologia: o retorno acumulado é calculado pela variação "
                    "do preço em reais entre a primeira e a última observação do período. "
                    "O risco é medido pelo desvio-padrão amostral dos retornos percentuais "
                    "entre observações de dias consecutivos. Dias sem coleta não geram "
                    "retornos artificiais."
                )

                # Tabela principal compacta para facilitar a leitura.
                st.subheader("Maiores retornos acumulados")
                tabela_principal = [
                    {
                        "Coleção": item["sigla"],
                        "Produto": item["nome"],
                        "Acabamento": item["acabamento"],
                        "Retorno (%)": round(item["retorno_acumulado_pct"], 2),
                        "Volatilidade (%)": round(item["volatilidade_diaria_pct"], 2),
                    }
                    for item in risco[:20]
                ]
                st.dataframe(
                    tabela_principal,
                    hide_index=True,
                    width="stretch",
                    height=min(420, 38 * (len(tabela_principal) + 1)),
                )

                with st.expander(
                    f"Consultar todas as {len(risco)} variantes e seus preços em BRL/USD"
                ):
                    tabela_completa = [
                        {
                            "Coleção": item["sigla"],
                            "Produto": item["nome"],
                            "Raridade": item["raridade"],
                            "Acabamento": item["acabamento"],
                            "Retorno (%)": round(item["retorno_acumulado_pct"], 2),
                            "Volatilidade (%)": round(item["volatilidade_diaria_pct"], 2),
                            "Preço inicial (US$)": moeda_usd(item["preco_usd_inicial"]),
                            "Preço inicial (R$)": moeda_brl(item["preco_brl_inicial"]),
                            "Preço final (R$)": moeda_brl(item["preco_brl_final"]),
                            "Retornos consecutivos": item["quantidade_retornos"],
                        }
                        for item in risco
                    ]
                    st.dataframe(
                        tabela_completa,
                        hide_index=True,
                        width="stretch",
                        height=420,
                    )

                exibir_produtos(
                    risco,
                    "Destaques de retorno",
                    limite=3,
                )

        # -------------------------------------------------------
        # PAINEL 6 — CARTEIRAS
        # -------------------------------------------------------
        with abas[5]:
            renderizar_carteiras(
                group_id,
                data_inicio,
                data_fim,
            )

    finally:
        conn.close()


renderizar()
