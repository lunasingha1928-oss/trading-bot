"""
Order placement logic — sits between the CLI and the raw API client.
Responsible for:
 - calling the client
 - logging a clean order summary
 - formatting and returning a human-readable result dict
"""

import logging
from decimal import Decimal
from typing import Optional

from bot.client import BinanceClient, BinanceAPIError

logger = logging.getLogger("trading_bot.orders")


def _fmt(value: Optional[str], default: str = "N/A") -> str:
    """Return a clean string or default when value is missing / empty / '0'."""
    if value is None or str(value).strip() in ("", "0", "0.00000000"):
        return default
    return str(value)


def place_order(
    client: BinanceClient,
    symbol: str,
    side: str,
    order_type: str,
    quantity: Decimal,
    price: Optional[Decimal] = None,
    stop_price: Optional[Decimal] = None,
) -> dict:
    """
    Place an order and return a structured result dict.

    Keys in result:
        success (bool), order_id, client_order_id, status,
        symbol, side, type, orig_qty, executed_qty, avg_price,
        raw (the full Binance response)

    Raises:
        BinanceAPIError on API-level failures.
        RuntimeError on network failures.
        ValueError on unexpected response shape.
    """
    # ---- Log the outbound summary ----------------------------------------
    summary_parts = [
        f"symbol={symbol}",
        f"side={side}",
        f"type={order_type}",
        f"qty={quantity}",
    ]
    if price is not None:
        summary_parts.append(f"price={price}")
    if stop_price is not None:
        summary_parts.append(f"stopPrice={stop_price}")

    logger.info("Placing order: %s", " | ".join(summary_parts))

    # ---- Call the API -------------------------------------------------------
    try:
        raw = client.place_order(
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=str(quantity),
            price=str(price) if price else None,
            stop_price=str(stop_price) if stop_price else None,
        )
    except BinanceAPIError as exc:
        logger.error("Order rejected by API: code=%s message=%s", exc.code, exc.message)
        raise
    except RuntimeError as exc:
        logger.error("Order failed (network/timeout): %s", exc)
        raise

    # ---- Parse response -----------------------------------------------------
    if not isinstance(raw, dict):
        raise ValueError(f"Unexpected API response type: {type(raw)}")

    order_id = raw.get("orderId")
    status = raw.get("status", "UNKNOWN")
    executed_qty = _fmt(raw.get("executedQty"))
    avg_price = _fmt(raw.get("avgPrice"))

    logger.info(
        "Order accepted: orderId=%s | status=%s | executedQty=%s | avgPrice=%s",
        order_id,
        status,
        executed_qty,
        avg_price,
    )

    return {
        "success": True,
        "order_id": order_id,
        "client_order_id": raw.get("clientOrderId"),
        "status": status,
        "symbol": raw.get("symbol", symbol),
        "side": raw.get("side", side),
        "type": raw.get("type", order_type),
        "orig_qty": _fmt(raw.get("origQty")),
        "executed_qty": executed_qty,
        "avg_price": avg_price,
        "price": _fmt(raw.get("price")),
        "raw": raw,
    }


def print_order_summary(params: dict) -> None:
    """Print the order request summary to stdout."""
    print("\n" + "=" * 55)
    print("  ORDER REQUEST")
    print("=" * 55)
    print(f"  Symbol     : {params['symbol']}")
    print(f"  Side       : {params['side']}")
    print(f"  Type       : {params['order_type']}")
    print(f"  Quantity   : {params['quantity']}")
    if params.get("price"):
        print(f"  Price      : {params['price']}")
    if params.get("stop_price"):
        print(f"  Stop Price : {params['stop_price']}")
    print("=" * 55)


def print_order_result(result: dict) -> None:
    """Print the order response details to stdout."""
    print("\n" + "=" * 55)
    print("  ORDER RESPONSE")
    print("=" * 55)
    print(f"  Order ID        : {result['order_id']}")
    print(f"  Client Order ID : {result['client_order_id']}")
    print(f"  Status          : {result['status']}")
    print(f"  Symbol          : {result['symbol']}")
    print(f"  Side            : {result['side']}")
    print(f"  Type            : {result['type']}")
    print(f"  Orig Qty        : {result['orig_qty']}")
    print(f"  Executed Qty    : {result['executed_qty']}")
    print(f"  Avg Price       : {result['avg_price']}")
    if result["type"] == "LIMIT":
        print(f"  Limit Price     : {result['price']}")
    print("=" * 55)
    print(f"\n  ✅  Order submitted successfully!\n")
