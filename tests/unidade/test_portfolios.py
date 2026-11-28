from datetime import date, timedelta
from decimal import Decimal

import pytest

from src.portfolios.models import FxObservation, PortfolioConfig, PriceObservation
from src.portfolios.simulator import simulate_portfolios
from src.portfolios.strategies import (
    build_initial_positions,
    choose_one_variant_per_product,
    whole_units,
)

D0 = date(2026, 11, 17)
D1 = date(2026, 11, 18)
D2 = date(2026, 11, 19)


def price(product_id, name, kind, usd, *, day=D0, rarity=None, finish="Normal", category=None):
    return PriceObservation(
        data=day,
        group_id=24380,
        product_id=product_id,
        nome=name,
        tipo_produto=kind,
        categoria_selado=category,
        raridade=rarity,
        acabamento=finish,
        market_price_usd=Decimal(str(usd)),
    )


def fx(day, buy="5.70", sell="5.80", cdi="0.05", observed=True, applied=None):
    return FxObservation(
        data=day,
        ptax_data_aplicada=applied or day,
        cotacao_compra=Decimal(buy),
        cotacao_venda=Decimal(sell),
        taxa_cdi_dia=Decimal(cdi),
        possui_observacao_cdi=observed,
    )


def basic_prices():
    return [
        price(644298, "Mega Evolution Booster Box", "selado", "299.25", category="Booster Box"),
        price(700001, "Acerola", "carta", "20", rarity="Special Illustration Rare", finish="Holofoil"),
        price(700002, "Ivy", "carta", "15", rarity="Illustration Rare", finish="Holofoil"),
        price(700003, "Vulpix", "carta", "14", rarity="Illustration Rare", finish="Holofoil"),
        price(700004, "Wally", "carta", "13", rarity="Special Illustration Rare", finish="Holofoil"),
        price(700005, "Lillie", "carta", "12", rarity="Ultra Rare", finish="Holofoil"),
        price(700006, "Card 6", "carta", "11", rarity="Double Rare", finish="Holofoil"),
        price(700007, "Card 7", "carta", "10", rarity="Double Rare", finish="Holofoil"),
        price(700008, "Card 8", "carta", "9", rarity="Double Rare", finish="Holofoil"),
        price(700009, "Card 9", "carta", "8", rarity="Double Rare", finish="Holofoil"),
        price(700010, "Card 10", "carta", "7", rarity="Double Rare", finish="Holofoil"),
        price(700011, "Card 11", "carta", "6", rarity="Double Rare", finish="Holofoil"),
        price(700012, "Card 12", "carta", "5", rarity="Double Rare", finish="Holofoil"),
    ]


def test_whole_units_respects_budget():
    assert whole_units(Decimal("200"), Decimal("99.85")) == 2
    assert whole_units(Decimal("100"), Decimal("127.45")) == 0


def test_selects_only_one_finish_per_product_and_max_price():
    rows = [
        price(1, "Card", "carta", "5", rarity="Double Rare", finish="Normal"),
        price(1, "Card", "carta", "7", rarity="Double Rare", finish="Holofoil"),
        price(2, "Other", "carta", "6", rarity="Rare", finish="Normal"),
    ]
    selected = choose_one_variant_per_product(rows)
    assert len(selected) == 2
    assert next(row for row in selected if row.product_id == 1).acabamento == "Holofoil"


def test_sealed_does_not_fallback_when_target_exists_but_is_unaffordable():
    rows = [
        price(644298, "Target Booster Box", "selado", "299.25"),
        price(99, "Cheaper other sealed", "selado", "10", category="Booster Pack"),
    ]
    positions, cash = build_initial_positions(rows, PortfolioConfig(group_id=24380), Decimal("5.7851"))
    sealed = [p for p in positions if p.carteira == "selado"]
    assert len(sealed) == 1
    assert sealed[0].product_id == 644298
    assert sealed[0].quantidade == 0
    assert cash["selado"] == Decimal("1000.00")


def test_sealed_fallback_only_when_target_is_missing():
    rows = [
        price(99, "Fallback sealed", "selado", "10", category="Booster Pack"),
        price(100, "More expensive fallback", "selado", "20", category="Tin"),
    ]
    positions, _ = build_initial_positions(rows, PortfolioConfig(group_id=24380), Decimal("5.80"))
    sealed = [p for p in positions if p.carteira == "selado"]
    assert sealed
    assert sealed[0].product_id == 100
    assert sealed[0].quantidade == 8
    assert "fallback" in sealed[0].motivo_selecao


def test_basket_and_own_holdings_are_integer_and_within_budgets():
    rows = basic_prices()
    positions, cash = build_initial_positions(rows, PortfolioConfig(group_id=24380), Decimal("5.80"))
    # A seleção fica registrada mesmo quando o orçamento por ativo não permite 1 unidade.
    assert len([p for p in positions if p.carteira == "cesta_raras"]) == 10
    assert len([p for p in positions if p.carteira == "propria"]) == 5
    for pos in positions:
        assert pos.quantidade >= 0
        assert int(pos.quantidade) == pos.quantidade
        assert pos.custo_total_brl <= pos.orcamento_brl
    assert cash["cesta_raras"] >= 0
    assert cash["propria"] >= 0


def test_simulation_produces_five_portfolios_and_no_future_prices():
    prices = basic_prices()
    # Novas observações somente em D1; simulador não pode antecipá-las em D0.
    prices += [
        price(700001, "Acerola", "carta", "25", day=D1, rarity="Special Illustration Rare", finish="Holofoil"),
        price(700001, "Acerola", "carta", "26", day=D2, rarity="Special Illustration Rare", finish="Holofoil"),
    ]
    fx_rows = [
        fx(D0, buy="5.70", sell="5.80", cdi="0.05", observed=True),
        fx(D1, buy="5.75", sell="5.85", cdi="0.05", observed=True),
        fx(D2, buy="5.80", sell="5.90", cdi="0.00", observed=False),
    ]
    result = simulate_portfolios(prices, fx_rows, PortfolioConfig(group_id=24380, sell_fee=Decimal("0.15")))
    baseline = simulate_portfolios(
        basic_prices(),
        [fx(D0, buy="5.70", sell="5.80", cdi="0.05", observed=True)],
        PortfolioConfig(group_id=24380, sell_fee=Decimal("0.15")),
    )
    assert len(result.daily_values) == 3 * 5
    assert {row.carteira for row in result.daily_values} == {
        "selado", "cesta_raras", "propria", "dolar", "cdi"
    }
    assert all(row.data <= D2 for row in result.daily_values)
    # First date price is the initial selection/valuation; later price does not alter D0.
    own_d0 = next(row for row in result.daily_values if row.carteira == "propria" and row.data == D0)
    baseline_own_d0 = next(row for row in baseline.daily_values if row.carteira == "propria")
    assert own_d0.valor_brl == baseline_own_d0.valor_brl


def test_fx_uses_buy_rate_for_liquidation_and_no_sale_fee_for_dollar():
    prices = basic_prices()
    fx_rows = [
        fx(D0, buy="5.70", sell="5.80", cdi="0", observed=False),
        fx(D1, buy="5.90", sell="6.00", cdi="0", observed=False),
    ]
    result = simulate_portfolios(prices, fx_rows, PortfolioConfig(group_id=24380, sell_fee=Decimal("0.15")))
    dollar_d0 = next(row for row in result.daily_values if row.carteira == "dolar" and row.data == D0)
    assert dollar_d0.taxa_venda == Decimal("0")
    assert dollar_d0.valor_brl == (Decimal("1000") / Decimal("5.80") * Decimal("5.70")).quantize(Decimal("0.01"))


def test_weekend_or_missing_cdi_observation_applies_zero():
    prices = basic_prices() + [
        price(700001, "Acerola", "carta", "21", day=D1, rarity="Special Illustration Rare", finish="Holofoil"),
        price(700001, "Acerola", "carta", "22", day=D2, rarity="Special Illustration Rare", finish="Holofoil"),
    ]
    fx_rows = [
        fx(D0, cdi="0.05", observed=True),
        fx(D1, cdi="0.05", observed=True),
        fx(D2, cdi="0.00", observed=False),
    ]
    result = simulate_portfolios(prices, fx_rows, PortfolioConfig(group_id=24380))
    cdi = [row for row in result.daily_values if row.carteira == "cdi"]
    assert cdi[0].valor_brl == Decimal("1000.00")
    assert cdi[1].valor_brl == Decimal("1000.50")
    assert cdi[2].valor_brl == Decimal("1000.50")


def test_rejects_future_ptax():
    prices = basic_prices()
    fx_rows = [
        fx(D0, applied=D1),
        fx(D1),
        fx(D2),
    ]
    with pytest.raises(ValueError, match="PTAX futura"):
        simulate_portfolios(prices, fx_rows, PortfolioConfig(group_id=24380))


def test_sell_fee_applies_to_physical_assets_but_not_cash_or_dollar():
    prices = [
        price(644298, "Mega Evolution Booster Box", "selado", "10", category="Booster Box"),
    ]
    fx_rows = [fx(D0, buy="5.70", sell="5.80", cdi="0", observed=False)]

    with_fee = simulate_portfolios(
        prices,
        fx_rows,
        PortfolioConfig(group_id=24380, sell_fee=Decimal("0.15")),
    )
    without_fee = simulate_portfolios(
        prices,
        fx_rows,
        PortfolioConfig(group_id=24380, sell_fee=Decimal("0")),
    )

    sealed_fee = next(row for row in with_fee.daily_values if row.carteira == "selado")
    sealed_no_fee = next(row for row in without_fee.daily_values if row.carteira == "selado")
    dollar_fee = next(row for row in with_fee.daily_values if row.carteira == "dolar")
    dollar_no_fee = next(row for row in without_fee.daily_values if row.carteira == "dolar")

    assert sealed_fee.valor_brl < sealed_no_fee.valor_brl
    assert dollar_fee.valor_brl == dollar_no_fee.valor_brl


def test_missing_daily_price_carries_last_observation_not_future_price():
    prices = basic_prices()
    # O ativo escolhido para a carteira própria só recebe novo preço em D2.
    prices += [
        price(700001, "Acerola", "carta", "30", day=D2, rarity="Special Illustration Rare", finish="Holofoil"),
    ]
    fx_rows = [
        fx(D0, buy="5.70", sell="5.80", cdi="0", observed=False),
        fx(D1, buy="5.75", sell="5.85", cdi="0", observed=False),
        fx(D2, buy="5.80", sell="5.90", cdi="0", observed=False),
    ]
    result = simulate_portfolios(prices, fx_rows, PortfolioConfig(group_id=24380, sell_fee=Decimal("0")))
    own_d1 = next(row for row in result.daily_values if row.carteira == "propria" and row.data == D1)
    # O preço antigo de USD 20 é carregado em D1 e convertido pela PTAX compra de 5,75.
    expected_gross = sum(
        Decimal(p.quantidade) * p.preco_compra_usd * Decimal("5.75")
        for p in result.positions if p.carteira == "propria"
    )
    assert own_d1.valor_posicoes_brl == expected_gross.quantize(Decimal("0.01"))
