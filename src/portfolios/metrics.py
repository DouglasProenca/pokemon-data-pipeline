from __future__ import annotations

from decimal import Decimal

from .models import DailyPortfolioValue, ZERO


def calculate_drawdowns(values: list[DailyPortfolioValue]) -> list[Decimal]:
    peak = ZERO
    result: list[Decimal] = []
    for row in values:
        peak = max(peak, row.valor_brl)
        if peak <= ZERO:
            result.append(ZERO)
        else:
            result.append(row.valor_brl / peak - Decimal("1"))
    return result


def maximum_drawdown(values: list[DailyPortfolioValue]) -> Decimal:
    drawdowns = calculate_drawdowns(values)
    return min(drawdowns, default=ZERO)
