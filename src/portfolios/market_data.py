from __future__ import annotations

from datetime import date

from .models import FxObservation, PriceObservation


def load_market_data(conn, group_id: int) -> tuple[list[PriceObservation], list[FxObservation]]:
    """Carrega preços do grupo e série diária FX/CDI da Gold DuckDB.

    Não altera o banco. Os preços nulos ou não positivos são ignorados;
    o simulador carrega a última observação válida anterior.
    """
    price_rows = conn.execute(
        """
        SELECT
            f.data,
            f.group_id,
            f.product_id,
            d.nome,
            d.tipo_produto,
            d.categoria_selado,
            d.raridade,
            f.acabamento,
            f.market_price_usd
        FROM fato_preco_diario f
        INNER JOIN dim_produto d
            ON d.group_id = f.group_id
           AND d.product_id = f.product_id
        WHERE f.group_id = ?
          AND f.market_price_usd IS NOT NULL
          AND f.market_price_usd > 0
        ORDER BY f.data, f.product_id, f.acabamento
        """,
        [group_id],
    ).fetchall()

    prices = [PriceObservation.from_values(*row) for row in price_rows]
    if not prices:
        raise ValueError(f"Nenhum preço válido encontrado para group_id={group_id}")

    last_date = max(row.data for row in prices)
    fx_rows = conn.execute(
        """
        SELECT
            data,
            ptax_data_aplicada,
            cotacao_compra,
            cotacao_venda,
            taxa_cdi_dia,
            possui_observacao_cdi
        FROM fato_cambio_diario
        WHERE data <= ?
        ORDER BY data
        """,
        [last_date],
    ).fetchall()

    fx = [FxObservation.from_values(*row) for row in fx_rows]
    if not fx:
        raise ValueError("Nenhuma observação PTAX/CDI encontrada na Gold")
    return prices, fx
