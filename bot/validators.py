"""
Input validation for trading bot parameters.
All validation errors raise ValueError with descriptive messages.
"""

from decimal import Decimal, InvalidOperation
from typing import Optional


VALID_SIDES = {"BUY", "SELL"}
VALID_ORDER_TYPES = {"MARKET", "LIMIT", "STOP_MARKET"}
MIN_QUANTITY = Decimal("0.001")


def validate_symbol(symbol: str) -> str:
    """Validate and normalise a trading symbol (e.g. BTCUSDT)."""
    symbol = symbol.strip().upper()
    if not symbol.isalnum():
        raise ValueError(f"Invalid symbol '{symbol}': must be alphanumeric (e.g. BTCUSDT).")
    if len(symbol) < 4 or len(symbol) > 20:
        raise ValueError(f"Invalid symbol '{symbol}': length must be between 4 and 20 characters.")
    return symbol


def validate_side(side: str) -> str:
    """Validate order side (BUY or SELL)."""
    side = side.strip().upper()
    if side not in VALID_SIDES:
        raise ValueError(f"Invalid side '{side}': must be one of {sorted(VALID_SIDES)}.")
    return side


def validate_order_type(order_type: str) -> str:
    """Validate order type."""
    order_type = order_type.strip().upper()
    if order_type not in VALID_ORDER_TYPES:
        raise ValueError(
            f"Invalid order type '{order_type}': must be one of {sorted(VALID_ORDER_TYPES)}."
        )
    return order_type


def validate_quantity(quantity: str) -> Decimal:
    """Validate and parse order quantity."""
    try:
        qty = Decimal(str(quantity))
    except InvalidOperation:
        raise ValueError(f"Invalid quantity '{quantity}': must be a positive number.")
    if qty <= 0:
        raise ValueError(f"Invalid quantity '{quantity}': must be greater than zero.")
    if qty < MIN_QUANTITY:
        raise ValueError(
            f"Invalid quantity '{quantity}': must be at least {MIN_QUANTITY}."
        )
    return qty


def validate_price(price: Optional[str], order_type: str) -> Optional[Decimal]:
    """
    Validate price parameter.
    Price is required for LIMIT and STOP_MARKET orders; ignored for MARKET.
    """
    if order_type in ("MARKET", "STOP_MARKET"):
        return None  # price not used for market orders

    if price is None or str(price).strip() == "":
        raise ValueError(f"Price is required for {order_type} orders.")

    try:
        p = Decimal(str(price))
    except InvalidOperation:
        raise ValueError(f"Invalid price '{price}': must be a positive number.")
    if p <= 0:
        raise ValueError(f"Invalid price '{price}': must be greater than zero.")
    return p


def validate_stop_price(stop_price: Optional[str], order_type: str) -> Optional[Decimal]:
    """Validate stop price, required for STOP_MARKET orders."""
    if order_type != "STOP_MARKET":
        return None

    if stop_price is None or str(stop_price).strip() == "":
        raise ValueError("Stop price is required for STOP_MARKET orders.")

    try:
        sp = Decimal(str(stop_price))
    except InvalidOperation:
        raise ValueError(f"Invalid stop price '{stop_price}': must be a positive number.")
    if sp <= 0:
        raise ValueError(f"Invalid stop price '{stop_price}': must be greater than zero.")
    return sp


def validate_all(
    symbol: str,
    side: str,
    order_type: str,
    quantity: str,
    price: Optional[str] = None,
    stop_price: Optional[str] = None,
) -> dict:
    """
    Run all validations and return a cleaned parameter dict.

    Returns:
        dict with keys: symbol, side, order_type, quantity, price, stop_price
    Raises:
        ValueError on any validation failure.
    """
    v_symbol = validate_symbol(symbol)
    v_side = validate_side(side)
    v_type = validate_order_type(order_type)
    v_qty = validate_quantity(quantity)
    v_price = validate_price(price, v_type)
    v_stop = validate_stop_price(stop_price, v_type)

    return {
        "symbol": v_symbol,
        "side": v_side,
        "order_type": v_type,
        "quantity": v_qty,
        "price": v_price,
        "stop_price": v_stop,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Advanced order validators
# ─────────────────────────────────────────────────────────────────────────────

def validate_oco(
    symbol: str,
    side: str,
    quantity: str,
    take_profit: str,
    stop_loss: str,
) -> dict:
    """Validate OCO parameters. Returns a cleaned dict."""
    v_symbol = validate_symbol(symbol)
    v_side   = validate_side(side)
    v_qty    = validate_quantity(quantity)

    try:
        tp = Decimal(str(take_profit))
        sl = Decimal(str(stop_loss))
    except InvalidOperation:
        raise ValueError("take_profit and stop_loss must be valid numbers.")

    if tp <= 0 or sl <= 0:
        raise ValueError("take_profit and stop_loss must be greater than zero.")
    if tp == sl:
        raise ValueError("take_profit and stop_loss prices must differ.")

    # For a SELL close (exiting a long): TP > SL.  For BUY close (short): TP < SL.
    if v_side == "SELL" and tp <= sl:
        raise ValueError(
            "For a SELL OCO (closing a long position), "
            "take_profit must be above stop_loss."
        )
    if v_side == "BUY" and tp >= sl:
        raise ValueError(
            "For a BUY OCO (closing a short position), "
            "take_profit must be below stop_loss."
        )

    return {
        "symbol": v_symbol,
        "side": v_side,
        "quantity": v_qty,
        "take_profit_price": tp,
        "stop_loss_price": sl,
    }


def validate_twap(
    symbol: str,
    side: str,
    total_quantity: str,
    slices: str,
    interval: str,
) -> dict:
    """Validate TWAP parameters. Returns a cleaned dict."""
    v_symbol = validate_symbol(symbol)
    v_side   = validate_side(side)
    v_qty    = validate_quantity(total_quantity)

    try:
        v_slices = int(slices)
    except (ValueError, TypeError):
        raise ValueError(f"slices must be a positive integer, got '{slices}'.")
    if v_slices < 1:
        raise ValueError("slices must be at least 1.")
    if v_slices > 100:
        raise ValueError("slices must not exceed 100.")

    try:
        v_interval = int(interval)
    except (ValueError, TypeError):
        raise ValueError(f"interval must be a non-negative integer (seconds), got '{interval}'.")
    if v_interval < 0:
        raise ValueError("interval must be >= 0 seconds.")

    return {
        "symbol": v_symbol,
        "side": v_side,
        "total_quantity": v_qty,
        "slices": v_slices,
        "interval_seconds": v_interval,
    }


def validate_grid(
    symbol: str,
    lower: str,
    upper: str,
    levels: str,
    qty_per_level: str,
) -> dict:
    """Validate Grid parameters. Returns a cleaned dict."""
    v_symbol = validate_symbol(symbol)

    try:
        v_lower = Decimal(str(lower))
        v_upper = Decimal(str(upper))
    except InvalidOperation:
        raise ValueError("lower and upper prices must be valid numbers.")
    if v_lower <= 0 or v_upper <= 0:
        raise ValueError("lower and upper prices must be greater than zero.")
    if v_lower >= v_upper:
        raise ValueError("lower price must be strictly less than upper price.")

    try:
        v_levels = int(levels)
    except (ValueError, TypeError):
        raise ValueError(f"levels must be a positive integer, got '{levels}'.")
    if v_levels < 2:
        raise ValueError("levels must be at least 2.")
    if v_levels > 50:
        raise ValueError("levels must not exceed 50.")

    v_qty = validate_quantity(qty_per_level)

    return {
        "symbol": v_symbol,
        "lower_price": v_lower,
        "upper_price": v_upper,
        "levels": v_levels,
        "qty_per_level": v_qty,
    }
