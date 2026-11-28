from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Iterable, Optional

from .models import (
    CENT,
    ZERO,
    PortfolioConfig,
    PortfolioPosition,
    PriceObservation,
)

ELIGIBLE_RARITIES = {
    "Double Rare",
    "Hyper Rare",
    "Illustration Rare",
    "Mega Attack Rare",
    "Mega Hyper Rare",
    "Special Illustration Rare",
    "Ultra Rare",
    "Black White Rare",
}

PORTFOLIOS = ("selado", "cesta_raras", "propria", "dolar", "cdi")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def whole_units(budget_brl: Decimal, unit_price_brl: Decimal) -> int:
    if unit_price_brl <= ZERO:
        raise ValueError("O preço unitário deve ser positivo")
    if budget_brl < ZERO:
        raise ValueError("O orçamento não pode ser negativo")
    return int((budget_brl / unit_price_brl).to_integral_value(rounding=ROUND_FLOOR))


def choose_one_variant_per_product(
    observations: Iterable[PriceObservation],
) -> list[PriceObservation]:
    """Escolhe o maior market_price por produto; empate pelo acabamento A-Z."""
    best: dict[tuple[int, int], PriceObservation] = {}
    for row in observations:
        key = (row.group_id, row.product_id)
        current = best.get(key)
        if current is None or (
            row.market_price_usd > current.market_price_usd
            or (
                row.market_price_usd == current.market_price_usd
                and row.acabamento < current.acabamento
            )
        ):
            best[key] = row
    return list(best.values())


def _position(
    carteira: str,
    observation: PriceObservation,
    quantity: int,
    ptax_venda: Decimal,
    budget: Decimal,
    reason: str,
    data_compra: Optional[date],
    ptax_data_compra: Optional[date],
) -> PortfolioPosition | None:
    if quantity < 0:
        raise ValueError("A quantidade comprada não pode ser negativa")
    unit_cost = money(observation.market_price_usd * ptax_venda)
    total_cost = money(unit_cost * quantity)
    return PortfolioPosition(
        carteira=carteira,
        group_id=observation.group_id,
        data_compra=data_compra,
        ptax_data_compra=ptax_data_compra,
        product_id=observation.product_id,
        nome=observation.nome,
        raridade=observation.raridade,
        acabamento=observation.acabamento,
        quantidade=quantity,
        preco_compra_usd=observation.market_price_usd,
        ptax_venda_compra=ptax_venda,
        custo_unitario_brl=unit_cost,
        custo_total_brl=total_cost,
        orcamento_brl=budget,
        motivo_selecao=reason,
    )


def build_initial_positions(
    prices_on_start: Iterable[PriceObservation],
    config: PortfolioConfig,
    ptax_venda: Decimal,
    data_compra: Optional[date] = None,
    ptax_data_compra: Optional[date] = None,
) -> tuple[list[PortfolioPosition], dict[str, Decimal]]:
    """Monta posições iniciais sem utilizar preços posteriores à data inicial.

    Retorna (posições, caixa_por_carteira). A carteira USD e a carteira CDI
    não possuem posições físicas; são tratadas pelo simulador.
    """
    prices = [
        row for row in prices_on_start
        if row.group_id == config.group_id and row.market_price_usd > ZERO
    ]
    positions: list[PortfolioPosition] = []
    cash = {name: config.initial_capital_brl for name in PORTFOLIOS}

    # 1) Selado: fallback somente se o Booster Box não tiver preço inicial.
    sealed = [row for row in prices if row.tipo_produto == "selado"]
    target_variants = [
        row for row in sealed
        if row.product_id == config.sealed_target_product_id
    ]
    target = (
        sorted(
            target_variants,
            key=lambda row: (-row.market_price_usd, row.acabamento),
        )[0]
        if target_variants else None
    )
    if target is None and sealed:
        target = sorted(
            sealed,
            key=lambda row: (-row.market_price_usd, row.product_id, row.acabamento),
        )[0]
        sealed_reason = "fallback: Booster Box sem preço na data inicial"
    else:
        sealed_reason = "ativo-alvo Booster Box disponível na data inicial"

    if target is not None:
        unit_cost = money(target.market_price_usd * ptax_venda)
        quantity = whole_units(config.initial_capital_brl, unit_cost)
        position = _position(
            "selado", target, quantity, ptax_venda,
            config.initial_capital_brl, sealed_reason,
            data_compra, ptax_data_compra,
        )
        if position is not None:
            positions.append(position)
            cash["selado"] -= position.custo_total_brl

    # 2) Cesta de raras: top 10 por market_price, um acabamento por produto.
    cards = [
        row for row in prices
        if row.tipo_produto == "carta" and row.raridade in ELIGIBLE_RARITIES
    ]
    cards_one_variant = choose_one_variant_per_product(cards)
    basket = sorted(
        cards_one_variant,
        key=lambda row: (-row.market_price_usd, row.product_id),
    )[: config.rare_card_count]
    for card in basket:
        budget = config.rare_budget_per_card_brl
        unit_cost = money(card.market_price_usd * ptax_venda)
        quantity = whole_units(budget, unit_cost)
        position = _position(
            "cesta_raras", card, quantity, ptax_venda, budget,
            "entre as cartas elegíveis de maior market_price na data inicial",
            data_compra, ptax_data_compra,
        )
        if position is not None:
            positions.append(position)
            cash["cesta_raras"] -= position.custo_total_brl

    # 3) Carteira própria: cinco cartas físicas acessíveis, orçamento de R$ 200/carta.
    own_candidates = [
        row for row in cards_one_variant
        if money(row.market_price_usd * ptax_venda) <= config.own_max_unit_price_brl
    ]
    own_candidates.sort(key=lambda row: (-row.market_price_usd, row.product_id))
    own_selection = own_candidates[: config.own_card_count]
    for card in own_selection:
        budget = config.own_budget_per_card_brl
        unit_cost = money(card.market_price_usd * ptax_venda)
        quantity = whole_units(budget, unit_cost)
        position = _position(
            "propria", card, quantity, ptax_venda, budget,
            "carta rara física acessível selecionada pela estratégia própria",
            data_compra, ptax_data_compra,
        )
        if position is not None:
            positions.append(position)
            cash["propria"] -= position.custo_total_brl

    # Dólar e CDI não compram ativos físicos.
    for name in ("selado", "cesta_raras", "propria"):
        cash[name] = money(cash[name])
        if cash[name] < ZERO:
            raise AssertionError(f"Caixa negativo na montagem de {name}")

    return positions, cash
