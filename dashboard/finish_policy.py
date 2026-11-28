ACABAMENTO_PREFERENCIAL_CTE = """
acabamento_preferencial AS (
    SELECT
        group_id,
        product_id,
        acabamento
    FROM (
        SELECT DISTINCT
            f.group_id,
            f.product_id,
            f.acabamento,

            ROW_NUMBER() OVER (
                PARTITION BY f.group_id, f.product_id
                ORDER BY
                    CASE f.acabamento
                        WHEN 'Normal' THEN 1
                        WHEN 'Holofoil' THEN 2
                        WHEN 'Reverse Holofoil' THEN 3
                        ELSE 99
                    END,
                    f.acabamento
            ) AS ordem

        FROM fato_preco_diario f

        INNER JOIN dim_produto d
            ON d.produto_sk = f.produto_sk

        WHERE d.tipo_produto = 'carta'
          AND f.market_price_brl IS NOT NULL
    ) candidatos

    WHERE ordem = 1
)
"""


FILTRO_ACABAMENTO_PREFERENCIAL = """
(
    (? = 'Preferencial' AND f.acabamento = ap.acabamento)
    OR
    (? <> 'Preferencial' AND f.acabamento = ?)
)
"""