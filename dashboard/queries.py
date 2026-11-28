
from datetime import date

from dashboard.finish_policy import (
    ACABAMENTO_PREFERENCIAL_CTE,
    FILTRO_ACABAMENTO_PREFERENCIAL,
)

import duckdb


RARIDADES_DOUBLE_RARE_OU_SUPERIOR = [
    "Double Rare",
    "Hyper Rare",
    "Illustration Rare",
    "Mega Attack Rare",
    "Mega Hyper Rare",
    "Special Illustration Rare",
    "Ultra Rare",
    "Black White Rare",
]


def registros(cursor):
    colunas = [item[0] for item in cursor.description]
    return [
        dict(zip(colunas, linha))
        for linha in cursor.fetchall()
    ]


def consultar_ranking_valorizacao(
    conn: duckdb.DuckDBPyConnection,
    group_id: int,
    data_inicio: date,
    data_fim: date,
    preco_minimo_usd: float = 1.0,
    limite: int = 10,
):
    """
    Ranking de valorização por produto e acabamento.

    Decompõe a variação absoluta em BRL:
      efeito_carta = (P1 - P0) * FX0
      efeito_dolar = P0 * (FX1 - FX0)
      efeito_interacao = (P1 - P0) * (FX1 - FX0)

    A soma dos três efeitos corresponde à variação total em BRL.
    """

    sql = """
        WITH historico AS (
            SELECT
                d.group_id,
                d.product_id,
                d.nome,
                d.raridade,
                d.image_url,
                d.url,
                f.acabamento,

                FIRST_VALUE(f.data) OVER w AS data_inicial,
                LAST_VALUE(f.data) OVER w AS data_final,

                FIRST_VALUE(f.market_price_usd) OVER w
                    AS preco_usd_inicial,

                LAST_VALUE(f.market_price_usd) OVER w
                    AS preco_usd_final,

                FIRST_VALUE(f.cotacao_venda) OVER w
                    AS ptax_inicial,

                LAST_VALUE(f.cotacao_venda) OVER w
                    AS ptax_final,

                ROW_NUMBER() OVER (
                    PARTITION BY
                        f.group_id,
                        f.product_id,
                        f.acabamento
                    ORDER BY f.data DESC
                ) AS rn

            FROM fato_preco_diario f

            INNER JOIN dim_produto d
                ON d.produto_sk = f.produto_sk

            WHERE f.group_id = ?
              AND d.tipo_produto = 'carta'
              AND f.data BETWEEN ? AND ?
              AND f.market_price_usd IS NOT NULL
              AND f.cotacao_venda IS NOT NULL

            WINDOW w AS (
                PARTITION BY
                    f.group_id,
                    f.product_id,
                    f.acabamento
                ORDER BY f.data
                ROWS BETWEEN UNBOUNDED PRECEDING
                         AND UNBOUNDED FOLLOWING
            )
        ),

        pares AS (
            SELECT *
            FROM historico
            WHERE rn = 1
              AND data_final > data_inicial
              AND preco_usd_inicial > ?
        ),

        efeitos AS (
            SELECT
                *,
                preco_usd_inicial * ptax_inicial
                    AS preco_brl_inicial,

                preco_usd_final * ptax_final
                    AS preco_brl_final,

                (preco_usd_final - preco_usd_inicial)
                    * ptax_inicial
                    AS efeito_carta_brl,

                preco_usd_inicial
                    * (ptax_final - ptax_inicial)
                    AS efeito_dolar_brl,

                (preco_usd_final - preco_usd_inicial)
                    * (ptax_final - ptax_inicial)
                    AS efeito_interacao_brl

            FROM pares
        )

        SELECT
            *,
            preco_brl_final - preco_brl_inicial
                AS variacao_total_brl,

            (
                preco_brl_final / NULLIF(preco_brl_inicial, 0) - 1
            ) * 100 AS retorno_total_pct,

            (
                preco_usd_final / NULLIF(preco_usd_inicial, 0) - 1
            ) * 100 AS retorno_usd_pct

        FROM efeitos
        ORDER BY retorno_total_pct DESC
    """

    parametros = [
        group_id,
        data_inicio,
        data_fim,
        preco_minimo_usd,
    ]

    resultado = registros(conn.execute(sql, parametros))

    maiores = sorted(
        resultado,
        key=lambda item: item["retorno_total_pct"],
        reverse=True,
    )[:limite]

    menores = sorted(
        resultado,
        key=lambda item: item["retorno_total_pct"],
    )[:limite]

    return maiores, menores


def consultar_evolucao_selados_vs_cartas(
    conn: duckdb.DuckDBPyConnection,
    group_id: int,
    data_inicio: date,
    data_fim: date,
    acabamento: str = "Preferencial",
):
    """
    Índice base 100:
      - média de preço dos produtos selados;
      - soma dos preços das cartas Double Rare ou superior.

    'Todos' considera cada acabamento como uma variante independente.
    """

    sql = f"""
    WITH {ACABAMENTO_PREFERENCIAL_CTE},

    selados AS (
        SELECT
            f.data,
            AVG(f.market_price_brl) AS valor_medio_brl,
            AVG(f.market_price_usd) AS valor_medio_usd

        FROM fato_preco_diario f

        INNER JOIN dim_produto d
            ON d.produto_sk = f.produto_sk

        WHERE f.group_id = ?
          AND d.tipo_produto = 'selado'
          AND f.data BETWEEN ? AND ?
          AND f.market_price_brl IS NOT NULL

        GROUP BY f.data
    ),

    cartas AS (
        SELECT
            f.data,
            SUM(f.market_price_brl) AS valor_total_brl,
            SUM(f.market_price_usd) AS valor_total_usd,
            COUNT(DISTINCT f.product_id) AS quantidade_cartas

        FROM fato_preco_diario f

        INNER JOIN dim_produto d
            ON d.produto_sk = f.produto_sk

        INNER JOIN acabamento_preferencial ap
            ON ap.group_id = f.group_id
           AND ap.product_id = f.product_id

        WHERE f.group_id = ?
          AND d.tipo_produto = 'carta'
          AND d.raridade IN (
              'Double Rare',
              'Hyper Rare',
              'Illustration Rare',
              'Mega Attack Rare',
              'Mega Hyper Rare',
              'Special Illustration Rare',
              'Ultra Rare',
              'Black White Rare'
          )
          AND f.data BETWEEN ? AND ?
          AND f.market_price_brl IS NOT NULL
          AND {FILTRO_ACABAMENTO_PREFERENCIAL}

        GROUP BY f.data
    ),

    indice_selados AS (
        SELECT
            *,
            valor_medio_brl
                / FIRST_VALUE(valor_medio_brl) OVER (
                    ORDER BY data
                ) * 100 AS indice_selados
        FROM selados
    ),

    indice_cartas AS (
        SELECT
            *,
            valor_total_brl
                / FIRST_VALUE(valor_total_brl) OVER (
                    ORDER BY data
                ) * 100 AS indice_cartas
        FROM cartas
    )

    SELECT
        COALESCE(s.data, c.data) AS data,
        s.valor_medio_brl,
        s.valor_medio_usd,
        s.indice_selados,
        c.valor_total_brl,
        c.valor_total_usd,
        c.quantidade_cartas,
        c.indice_cartas

    FROM indice_selados s

    FULL OUTER JOIN indice_cartas c
        ON s.data = c.data

    ORDER BY data
    """

    parametros = [
        group_id,
        data_inicio,
        data_fim,
        group_id,
        data_inicio,
        data_fim,
        acabamento,
        acabamento,
        acabamento,
    ]

    return registros(conn.execute(sql, parametros))


def consultar_indice_colecoes(
    conn: duckdb.DuckDBPyConnection,
    data_inicio: date,
    data_fim: date,
    acabamento: str = "Preferencial",
):
    """
    Índice base 100 por coleção:
      - valor BRL de uma unidade de cada produto carta
        no acabamento selecionado;
      - índice PTAX de venda, com a mesma data-base
        de cada coleção.

    Cada série utiliza sua própria primeira data disponível.
    """

    sql = f"""
    WITH {ACABAMENTO_PREFERENCIAL_CTE},

    valores_colecao AS (
        SELECT
            f.data,
            c.group_id,
            c.sigla,
            c.nome AS colecao,
            c.serie,
            SUM(f.market_price_brl) AS valor_brl,
            SUM(f.market_price_usd) AS valor_usd,
            COUNT(DISTINCT f.product_id) AS quantidade_cartas

        FROM fato_preco_diario f

        INNER JOIN dim_produto d
            ON d.produto_sk = f.produto_sk

        INNER JOIN dim_colecao c
            ON c.group_id = f.group_id

        INNER JOIN acabamento_preferencial ap
            ON ap.group_id = f.group_id
           AND ap.product_id = f.product_id

        WHERE d.tipo_produto = 'carta'
          AND f.data BETWEEN ? AND ?
          AND f.market_price_brl IS NOT NULL
          AND {FILTRO_ACABAMENTO_PREFERENCIAL}

        GROUP BY
            f.data,
            c.group_id,
            c.sigla,
            c.nome,
            c.serie
    ),

    com_ptax AS (
        SELECT
            v.*,
            fx.cotacao_venda
        FROM valores_colecao v
        LEFT JOIN fato_cambio_diario fx
            ON fx.data = v.data
        WHERE fx.cotacao_venda IS NOT NULL
    ),

    indices AS (
        SELECT
            *,
            valor_brl / FIRST_VALUE(valor_brl) OVER w
                * 100 AS indice_colecao,

            cotacao_venda / FIRST_VALUE(cotacao_venda) OVER w
                * 100 AS indice_ptax

        FROM com_ptax

        WINDOW w AS (
            PARTITION BY group_id
            ORDER BY data
            ROWS BETWEEN UNBOUNDED PRECEDING
                     AND UNBOUNDED FOLLOWING
        )
    )

    SELECT *
    FROM indices
    ORDER BY sigla, data
    """

    parametros = [
        data_inicio,
        data_fim,
        acabamento,
        acabamento,
        acabamento,
    ]

    return registros(conn.execute(sql, parametros))



def consultar_concentracao_raridade(
    conn: duckdb.DuckDBPyConnection,
    group_id: int,
    data_referencia: date,
    acabamento: str = "Preferencial",
):
    """
    Participação do valor por raridade e quantidade de cartas
    necessária para alcançar 80% do valor total.

    Preferencial seleciona uma variante por carta:
    Normal > Holofoil > Reverse Holofoil.

    A variante selecionada permanece estável no histórico.
    """

    sql_raridade = f"""
        WITH {ACABAMENTO_PREFERENCIAL_CTE},

        historico AS (
            SELECT
                d.group_id,
                d.product_id,
                d.nome,
                COALESCE(d.raridade, 'Não informada') AS raridade,
                f.acabamento,
                f.market_price_usd,
                f.market_price_brl,
                f.data,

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
              AND {FILTRO_ACABAMENTO_PREFERENCIAL}
        ),

        itens AS (
            SELECT
                product_id,
                nome,
                raridade,
                acabamento,
                market_price_usd,
                market_price_brl
            FROM historico
            WHERE rn = 1
        ),

        total AS (
            SELECT
                SUM(market_price_brl) AS valor_total
            FROM itens
        ),

        raridades AS (
            SELECT
                raridade,
                COUNT(DISTINCT product_id) AS quantidade_cartas,
                SUM(market_price_brl) AS valor_brl,
                SUM(market_price_usd) AS valor_usd

            FROM itens

            GROUP BY raridade
        )

        SELECT
            r.*,
            r.valor_brl / NULLIF(t.valor_total, 0) * 100
                AS participacao_pct

        FROM raridades r
        CROSS JOIN total t

        ORDER BY r.valor_brl DESC
    """

    parametros = [
        group_id,
        data_referencia,
        acabamento,
        acabamento,
        acabamento,
    ]

    por_raridade = registros(
        conn.execute(sql_raridade, parametros)
    )

    sql_80 = f"""
        WITH {ACABAMENTO_PREFERENCIAL_CTE},

        historico AS (
            SELECT
                d.group_id,
                d.product_id,
                f.acabamento,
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
              AND {FILTRO_ACABAMENTO_PREFERENCIAL}
        ),

        itens AS (
            SELECT
                product_id,
                market_price_brl
            FROM historico
            WHERE rn = 1
        ),

        ranking AS (
            SELECT
                product_id,
                market_price_brl,

                ROW_NUMBER() OVER (
                    ORDER BY market_price_brl DESC
                ) AS posicao,

                SUM(market_price_brl) OVER (
                    ORDER BY market_price_brl DESC
                    ROWS BETWEEN UNBOUNDED PRECEDING
                             AND CURRENT ROW
                ) AS valor_acumulado,

                SUM(market_price_brl) OVER ()
                    AS valor_total

            FROM itens
        )

        SELECT
            COALESCE(
                MIN(posicao) FILTER (
                    WHERE valor_acumulado >= valor_total * 0.80
                ),
                0
            ) AS quantidade_itens,

            COALESCE(MAX(valor_total), 0) AS valor_total_brl

        FROM ranking
    """

    resultado_80 = conn.execute(
        sql_80,
        parametros,
    ).fetchone()

    return {
        "por_raridade": por_raridade,
        "quantidade_itens_80": resultado_80[0],
        "valor_total_brl": resultado_80[1],
    }



def consultar_risco_retorno(
    conn: duckdb.DuckDBPyConnection,
    data_inicio: date,
    data_fim: date,
    preco_minimo_usd: float = 5.0,
    acabamento: str = "Todos",
):
    """
    Retorno acumulado em BRL e volatilidade amostral
    das variações diárias observadas em dias consecutivos.

    Exige preço inicial acima do limite em USD e
    pelo menos duas variações diárias consecutivas.
    """

    sql = """
        WITH base AS (
            SELECT
                f.group_id,
                f.product_id,
                d.nome,
                d.raridade,
                d.image_url,
                d.url,
                c.sigla,
                f.acabamento,
                f.data,
                f.market_price_usd,
                f.market_price_brl,

                FIRST_VALUE(f.data) OVER w AS data_inicial,
                LAST_VALUE(f.data) OVER w AS data_final,

                FIRST_VALUE(f.market_price_usd) OVER w
                    AS preco_usd_inicial,

                FIRST_VALUE(f.market_price_brl) OVER w
                    AS preco_brl_inicial,

                LAST_VALUE(f.market_price_brl) OVER w
                    AS preco_brl_final,

                LAG(f.data) OVER w_diario
                    AS data_anterior,

                LAG(f.market_price_brl) OVER w_diario
                    AS preco_brl_anterior,

                ROW_NUMBER() OVER (
                    PARTITION BY
                        f.group_id,
                        f.product_id,
                        f.acabamento
                    ORDER BY f.data DESC
                ) AS rn

            FROM fato_preco_diario f

            INNER JOIN dim_produto d
                ON d.produto_sk = f.produto_sk

            INNER JOIN dim_colecao c
                ON c.group_id = f.group_id

            WHERE d.tipo_produto = 'carta'
              AND f.data BETWEEN ? AND ?
              AND f.market_price_usd IS NOT NULL
              AND f.market_price_brl IS NOT NULL
              AND f.market_price_brl > 0
              AND (? = 'Todos' OR f.acabamento = ?)

            WINDOW
                w AS (
                    PARTITION BY
                        f.group_id,
                        f.product_id,
                        f.acabamento
                    ORDER BY f.data
                    ROWS BETWEEN UNBOUNDED PRECEDING
                             AND UNBOUNDED FOLLOWING
                ),

                w_diario AS (
                    PARTITION BY
                        f.group_id,
                        f.product_id,
                        f.acabamento
                    ORDER BY f.data
                )
        ),

        variacoes AS (
            SELECT
                *,
                CASE
                    WHEN data_anterior IS NOT NULL
                     AND DATE_DIFF(
                            'day',
                            data_anterior,
                            data
                         ) = 1
                    THEN (
                        market_price_brl
                        / NULLIF(preco_brl_anterior, 0) - 1
                    ) * 100
                END AS retorno_diario_pct

            FROM base
        ),

        risco AS (
            SELECT
                group_id,
                product_id,
                acabamento,
                COUNT(retorno_diario_pct) AS quantidade_retornos,
                STDDEV_SAMP(retorno_diario_pct)
                    AS volatilidade_diaria_pct

            FROM variacoes

            GROUP BY
                group_id,
                product_id,
                acabamento
        ),

        ultimo AS (
            SELECT *
            FROM variacoes
            WHERE rn = 1
              AND data_final > data_inicial
              AND preco_usd_inicial > ?
        )

        SELECT
            u.group_id,
            u.sigla,
            u.product_id,
            u.nome,
            u.raridade,
            u.acabamento,
            u.image_url,
            u.url,
            u.data_inicial,
            u.data_final,
            u.preco_usd_inicial,
            u.preco_brl_inicial,
            u.preco_brl_final,

            (
                u.preco_brl_final
                / NULLIF(u.preco_brl_inicial, 0) - 1
            ) * 100 AS retorno_acumulado_pct,

            r.volatilidade_diaria_pct,
            r.quantidade_retornos

        FROM ultimo u

        INNER JOIN risco r
            ON r.group_id = u.group_id
           AND r.product_id = u.product_id
           AND r.acabamento = u.acabamento

        WHERE r.quantidade_retornos >= 2
          AND r.volatilidade_diaria_pct IS NOT NULL

        ORDER BY retorno_acumulado_pct DESC
    """

    parametros = [
        data_inicio,
        data_fim,
        acabamento,
        acabamento,
        preco_minimo_usd,
    ]

    return registros(conn.execute(sql, parametros))
