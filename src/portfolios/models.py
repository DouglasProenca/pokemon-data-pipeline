from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional


ZERO = Decimal("0")
CENT = Decimal("0.01")


@dataclass(frozen=True)
class PortfolioConfig:
    group_id: int
    initial_capital_brl: Decimal = Decimal("1000.00")
    sell_fee: Decimal = Decimal("0.15")
    sealed_target_product_id: int = 644298
    rare_card_count: int = 10
    rare_budget_per_card_brl: Decimal = Decimal("100.00")
    own_card_count: int = 5
    own_budget_per_card_brl: Decimal = Decimal("200.00")
    own_max_unit_price_brl: Decimal = Decimal("200.00")

    def __post_init__(self) -> None:
        if self.group_id <= 0:
            raise ValueError("group_id deve ser positivo")
        if self.initial_capital_brl <= ZERO:
            raise ValueError("O capital inicial deve ser positivo")
        if not ZERO <= self.sell_fee < Decimal("1"):
            raise ValueError("sell_fee deve estar entre 0 (inclusive) e 1 (exclusive)")
        if self.rare_card_count <= 0 or self.own_card_count <= 0:
            raise ValueError("As quantidades de cartas devem ser positivas")


@dataclass(frozen=True)
class PriceObservation:
    data: date
    group_id: int
    product_id: int
    nome: str
    tipo_produto: str
    categoria_selado: Optional[str]
    raridade: Optional[str]
    acabamento: str
    market_price_usd: Decimal

    @classmethod
    def from_values(
        cls,
        data: date,
        group_id: int,
        product_id: int,
        nome: str,
        tipo_produto: str,
        categoria_selado: Optional[str],
        raridade: Optional[str],
        acabamento: str,
        market_price_usd: object,
    ) -> "PriceObservation":
        return cls(
            data=data,
            group_id=int(group_id),
            product_id=int(product_id),
            nome=str(nome),
            tipo_produto=str(tipo_produto),
            categoria_selado=categoria_selado,
            raridade=raridade,
            acabamento=str(acabamento or "Normal"),
            market_price_usd=Decimal(str(market_price_usd)),
        )


@dataclass(frozen=True)
class FxObservation:
    data: date
    ptax_data_aplicada: date
    cotacao_compra: Decimal
    cotacao_venda: Decimal
    taxa_cdi_dia: Decimal
    possui_observacao_cdi: bool

    @classmethod
    def from_values(
        cls,
        data: date,
        ptax_data_aplicada: date,
        cotacao_compra: object,
        cotacao_venda: object,
        taxa_cdi_dia: object,
        possui_observacao_cdi: bool,
    ) -> "FxObservation":
        return cls(
            data=data,
            ptax_data_aplicada=ptax_data_aplicada,
            cotacao_compra=Decimal(str(cotacao_compra)),
            cotacao_venda=Decimal(str(cotacao_venda)),
            taxa_cdi_dia=Decimal(str(taxa_cdi_dia or 0)),
            possui_observacao_cdi=bool(possui_observacao_cdi),
        )


@dataclass(frozen=True)
class PortfolioPosition:
    carteira: str
    group_id: int
    data_compra: Optional[date]
    ptax_data_compra: Optional[date]
    product_id: int
    nome: str
    raridade: Optional[str]
    acabamento: str
    quantidade: int
    preco_compra_usd: Decimal
    ptax_venda_compra: Decimal
    custo_unitario_brl: Decimal
    custo_total_brl: Decimal
    orcamento_brl: Decimal
    motivo_selecao: str


@dataclass(frozen=True)
class DailyPortfolioValue:
    data: date
    group_id: int
    carteira: str
    ptax_data_aplicada: date
    valor_brl: Decimal
    retorno_acumulado: Decimal
    taxa_venda: Decimal
    caixa_brl: Decimal
    valor_posicoes_brl: Decimal
    valor_usd: Decimal = ZERO
    drawdown: Decimal = ZERO
    cdi_aplicado_pct: Decimal = ZERO


@dataclass(frozen=True)
class DailyPositionValue:
    data: date
    group_id: int
    carteira: str
    product_id: int
    nome: str
    acabamento: str
    quantidade: int
    preco_market_usd: Decimal
    data_preco_aplicada: date
    ptax_data_aplicada: date
    valor_bruto_brl: Decimal
    taxa_venda: Decimal
    valor_liquido_brl: Decimal


@dataclass
class SimulationResult:
    group_id: int
    data_inicio: date
    data_fim: date
    config: PortfolioConfig
    daily_values: list[DailyPortfolioValue] = field(default_factory=list)
    positions: list[PortfolioPosition] = field(default_factory=list)
    position_values: list[DailyPositionValue] = field(default_factory=list)

    def by_portfolio(self, carteira: str) -> list[DailyPortfolioValue]:
        return [row for row in self.daily_values if row.carteira == carteira]
