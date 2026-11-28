from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from .metrics import calculate_drawdowns
from .models import (
    CENT,
    ZERO,
    DailyPositionValue,
    DailyPortfolioValue,
    FxObservation,
    PortfolioConfig,
    PriceObservation,
    SimulationResult,
)
from .strategies import PORTFOLIOS, build_initial_positions, money
from .validator import validate_simulation


def _fx_for_day(fx_rows: list[FxObservation], day: date) -> FxObservation:
    dated_rows = [row for row in fx_rows if row.data <= day]
    eligible = [row for row in dated_rows if row.ptax_data_aplicada <= day]
    if not eligible:
        if any(row.ptax_data_aplicada > day for row in dated_rows):
            raise ValueError(f"PTAX futura detectada para {day}")
        raise ValueError(f"Não há PTAX anterior ou coincidente a {day}")
    selected = max(eligible, key=lambda row: row.data)
    if selected.cotacao_compra <= ZERO or selected.cotacao_venda <= ZERO:
        raise ValueError(f"PTAX inválida para {day}")
    return selected


def _last_price(
    price_index: dict[tuple[int, str], list[PriceObservation]],
    group_id: int,
    position,
    day: date,
) -> PriceObservation | None:
    observations = price_index.get((position.product_id, position.acabamento), [])
    candidates = [row for row in observations if row.data <= day]
    return max(candidates, key=lambda row: row.data) if candidates else None


def simulate_portfolios(
    prices: list[PriceObservation],
    fx_rows: list[FxObservation],
    config: PortfolioConfig,
) -> SimulationResult:
    """Simula as cinco estratégias usando somente preços até cada data.

    A seleção inicial é feita exclusivamente na primeira data com preço do grupo.
    O valor diário de cartas/selados é de liquidação (PTAX compra menos taxa).
    Caixa residual e carteira CDI recebem CDI apenas quando há observação válida.
    """
    group_prices = [
        row for row in prices
        if row.group_id == config.group_id and row.market_price_usd > ZERO
    ]
    if not group_prices:
        raise ValueError(f"Sem preços para group_id={config.group_id}")

    start_date = min(row.data for row in group_prices)
    end_date = max(row.data for row in group_prices)
    initial_prices = [row for row in group_prices if row.data == start_date]
    fx_sorted = sorted(fx_rows, key=lambda row: row.data)

    initial_fx = _fx_for_day(fx_sorted, start_date)
    positions, cash = build_initial_positions(
        initial_prices,
        config,
        initial_fx.cotacao_venda,
        data_compra=start_date,
        ptax_data_compra=initial_fx.ptax_data_aplicada,
    )

    holdings = {
        name: [p for p in positions if p.carteira == name]
        for name in PORTFOLIOS
    }

    price_index: dict[tuple[int, str], list[PriceObservation]] = defaultdict(list)
    for row in group_prices:
        price_index[(row.product_id, row.acabamento)].append(row)
    for rows in price_index.values():
        rows.sort(key=lambda row: row.data)

    calendar = [row for row in fx_sorted if start_date <= row.data <= end_date]
    if not calendar or calendar[0].data != start_date:
        raise ValueError(
            "O fato_cambio_diario precisa ter uma linha para a primeira data da simulação"
        )

    initial_usd = config.initial_capital_brl / initial_fx.cotacao_venda
    dollar_balance = initial_usd
    cdi_balance = config.initial_capital_brl
    daily_rows: list[DailyPortfolioValue] = []
    daily_position_rows: list[DailyPositionValue] = []

    for fx in calendar:
        day = fx.data
        if fx.ptax_data_aplicada > day:
            raise ValueError(f"PTAX futura detectada em {day}")

        # A primeira data é a data-base da aplicação: a primeira remuneração
        # ocorre somente após a montagem inicial, em uma data posterior.
        cdi_rate_pct = (
            fx.taxa_cdi_dia
            if day > start_date and fx.possui_observacao_cdi
            else ZERO
        )
        cdi_factor = Decimal("1") + cdi_rate_pct / Decimal("100")

        # CDI remunera caixa residual e carteira CDI somente após a data-base
        # e apenas quando há observação válida.
        for name in ("selado", "cesta_raras", "propria"):
            cash[name] = money(cash[name] * cdi_factor)
        cdi_balance = money(cdi_balance * cdi_factor)

        values: dict[str, tuple[Decimal, Decimal, Decimal]] = {}
        for name in ("selado", "cesta_raras", "propria"):
            gross_positions = ZERO
            net_positions = ZERO
            for position in holdings[name]:
                if position.quantidade == 0:
                    continue
                observation = _last_price(
                    price_index, config.group_id, position, day
                )
                if observation is None:
                    continue
                gross_position = money(
                    Decimal(position.quantidade)
                    * observation.market_price_usd
                    * fx.cotacao_compra
                )
                net_position = money(
                    gross_position * (Decimal("1") - config.sell_fee)
                )
                gross_positions += gross_position
                net_positions += net_position
                daily_position_rows.append(DailyPositionValue(
                    data=day,
                    group_id=config.group_id,
                    carteira=name,
                    product_id=position.product_id,
                    nome=position.nome,
                    acabamento=position.acabamento,
                    quantidade=position.quantidade,
                    preco_market_usd=observation.market_price_usd,
                    data_preco_aplicada=observation.data,
                    ptax_data_aplicada=fx.ptax_data_aplicada,
                    valor_bruto_brl=gross_position,
                    taxa_venda=config.sell_fee,
                    valor_liquido_brl=net_position,
                ))
            net_positions = money(net_positions)
            total = money(cash[name] + net_positions)
            values[name] = (total, cash[name], net_positions)

        dollar_value = money(dollar_balance * fx.cotacao_compra)
        values["dolar"] = (dollar_value, ZERO, dollar_value)
        values["cdi"] = (cdi_balance, cdi_balance, ZERO)

        for name in PORTFOLIOS:
            total, cash_value, positions_value = values[name]
            fee_applied = config.sell_fee if name in {"selado", "cesta_raras", "propria"} else ZERO
            return_pct = total / config.initial_capital_brl - Decimal("1")
            usd_value = dollar_balance if name == "dolar" else ZERO
            daily_rows.append(DailyPortfolioValue(
                data=day,
                group_id=config.group_id,
                carteira=name,
                ptax_data_aplicada=fx.ptax_data_aplicada,
                valor_brl=total,
                retorno_acumulado=return_pct,
                taxa_venda=fee_applied,
                caixa_brl=cash_value,
                valor_posicoes_brl=positions_value,
                valor_usd=usd_value,
                cdi_aplicado_pct=cdi_rate_pct,
            ))

    # Drawdown é calculado em ordem cronológica, sem alterar valor/retorno.
    final_rows: list[DailyPortfolioValue] = []
    for name in PORTFOLIOS:
        series = sorted(
            [row for row in daily_rows if row.carteira == name],
            key=lambda row: row.data,
        )
        drawdowns = calculate_drawdowns(series)
        final_rows.extend(
            DailyPortfolioValue(
                data=row.data,
                group_id=row.group_id,
                carteira=row.carteira,
                ptax_data_aplicada=row.ptax_data_aplicada,
                valor_brl=row.valor_brl,
                retorno_acumulado=row.retorno_acumulado,
                taxa_venda=row.taxa_venda,
                caixa_brl=row.caixa_brl,
                valor_posicoes_brl=row.valor_posicoes_brl,
                valor_usd=row.valor_usd,
                drawdown=drawdown,
                cdi_aplicado_pct=row.cdi_aplicado_pct,
            )
            for row, drawdown in zip(series, drawdowns)
        )

    result = SimulationResult(
        group_id=config.group_id,
        data_inicio=start_date,
        data_fim=end_date,
        config=config,
        daily_values=sorted(final_rows, key=lambda row: (row.data, row.carteira)),
        positions=positions,
        position_values=daily_position_rows,
    )
    validate_simulation(result)
    return result
