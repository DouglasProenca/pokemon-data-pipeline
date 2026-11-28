from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from .models import SimulationResult, ZERO
from .strategies import PORTFOLIOS


def validate_simulation(result: SimulationResult) -> None:
    errors: list[str] = []
    rows_by_portfolio = defaultdict(list)
    keys = set()

    for row in result.daily_values:
        key = (row.data, row.group_id, row.carteira)
        if key in keys:
            errors.append(f"Linha diária duplicada: {key}")
        keys.add(key)
        rows_by_portfolio[row.carteira].append(row)

        if row.valor_brl < ZERO:
            errors.append(f"Patrimônio negativo: {key}")
        if row.caixa_brl < ZERO:
            errors.append(f"Caixa negativo: {key}")
        if not ZERO <= row.taxa_venda < Decimal("1"):
            errors.append(f"Taxa de venda inválida: {key}")
        if row.ptax_data_aplicada > row.data:
            errors.append(f"PTAX futura na série diária: {key}")

    for name in PORTFOLIOS:
        rows = sorted(rows_by_portfolio.get(name, []), key=lambda r: r.data)
        if not rows:
            errors.append(f"Carteira sem série diária: {name}")
            continue
        first = rows[0]
        if first.data != result.data_inicio:
            errors.append(f"Data inicial incorreta para {name}")
        expected_return = first.valor_brl / result.config.initial_capital_brl - Decimal("1")
        if abs(first.retorno_acumulado - expected_return) > Decimal("0.0000001"):
            errors.append(f"Retorno inicial inconsistente para {name}")
        if name == "cdi" and first.valor_brl != result.config.initial_capital_brl:
            errors.append("A carteira CDI deve iniciar com o capital integral na data-base")

    for detail in result.position_values:
        if detail.data_preco_aplicada > detail.data:
            errors.append(
                f"Preço futuro na posição {detail.product_id} em {detail.data}"
            )
        if detail.ptax_data_aplicada > detail.data:
            errors.append(
                f"PTAX futura na posição {detail.product_id} em {detail.data}"
            )

    for position in result.positions:
        if position.quantidade < 0:
            errors.append(f"Quantidade negativa: {position}")
        if int(position.quantidade) != position.quantidade:
            errors.append(f"Quantidade fracionária: {position}")
        if position.custo_total_brl > position.orcamento_brl:
            errors.append(f"Orçamento excedido: {position}")

    if errors:
        raise ValueError("Falha na validação da simulação:\n- " + "\n- ".join(errors))
