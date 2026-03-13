"""
Advanced order strategies: OCO, TWAP, and Grid.

OCO  — One-Cancels-the-Other: places a STOP_MARKET (stop-loss) and a
       TAKE_PROFIT_MARKET (take-profit) simultaneously. Binance Futures
       enforces mutual cancellation natively when both legs are open.

TWAP — Time-Weighted Average Price: splits a total quantity into N equal
       slices and fires a market order every `interval` seconds.

Grid — Places N limit buy orders below and N limit sell orders above the
       midpoint, evenly spaced between a lower and upper price bound.
"""

import logging
import time
from decimal import Decimal, ROUND_DOWN
from typing import Optional

from bot.client import BinanceClient, BinanceAPIError

logger = logging.getLogger("trading_bot.advanced")

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _fmt_qty(qty: Decimal, step: str = "0.001") -> str:
    """Round quantity down to the nearest step and return as a clean string."""
    quantized = qty.quantize(Decimal(step), rounding=ROUND_DOWN)
    return format(quantized, "f")


def _fmt_price(price: Decimal, tick: str = "0.10") -> str:
    """Round price to the nearest tick and return as a clean string."""
    quantized = price.quantize(Decimal(tick), rounding=ROUND_DOWN)
    return format(quantized, "f")


# ─────────────────────────────────────────────────────────────────────────────
# OCO
# ─────────────────────────────────────────────────────────────────────────────

def place_oco(
    client: BinanceClient,
    symbol: str,
    side: str,
    quantity: Decimal,
    take_profit_price: Decimal,
    stop_loss_price: Decimal,
) -> dict:
    """
    Simulate an OCO by placing two conditional orders:
      Leg 1: TAKE_PROFIT_MARKET — triggers when price reaches take_profit_price
      Leg 2: STOP_MARKET        — triggers when price reaches stop_loss_price

    On Binance Futures, closing either leg does NOT automatically cancel the
    other in all account modes. The caller (or a monitoring process) should
    cancel the surviving leg after the first fills. This is documented in the
    README.

    Args:
        client:             Authenticated BinanceClient instance.
        symbol:             e.g. "BTCUSDT"
        side:               "BUY" or "SELL" — the CLOSING side of the position
        quantity:           Total quantity to close.
        take_profit_price:  Price at which to take profit.
        stop_loss_price:    Price at which to cut losses.

    Returns:
        dict with keys: take_profit_order, stop_loss_order, symbol, side, qty
    """
    qty_str = _fmt_qty(quantity)
    tp_str  = _fmt_price(take_profit_price)
    sl_str  = _fmt_price(stop_loss_price)

    logger.info(
        "OCO | symbol=%s | side=%s | qty=%s | take_profit=%s | stop_loss=%s",
        symbol, side, qty_str, tp_str, sl_str,
    )

    # --- Leg 1: Take-profit --------------------------------------------------
    try:
        tp_resp = client.place_take_profit_market(
            symbol=symbol,
            side=side,
            quantity=qty_str,
            stop_price=tp_str,
        )
        logger.info("OCO take-profit leg placed: orderId=%s", tp_resp.get("orderId"))
    except (BinanceAPIError, RuntimeError) as exc:
        logger.error("OCO take-profit leg FAILED: %s", exc)
        raise

    # --- Leg 2: Stop-loss ----------------------------------------------------
    try:
        sl_resp = client.place_order(
            symbol=symbol,
            side=side,
            order_type="STOP_MARKET",
            quantity=qty_str,
            stop_price=sl_str,
        )
        logger.info("OCO stop-loss leg placed: orderId=%s", sl_resp.get("orderId"))
    except (BinanceAPIError, RuntimeError) as exc:
        logger.error(
            "OCO stop-loss leg FAILED (take-profit leg %s is still open): %s",
            tp_resp.get("orderId"), exc,
        )
        raise

    return {
        "strategy": "OCO",
        "symbol": symbol,
        "side": side,
        "quantity": qty_str,
        "take_profit_order": tp_resp,
        "stop_loss_order": sl_resp,
    }


def print_oco_result(result: dict) -> None:
    tp = result["take_profit_order"]
    sl = result["stop_loss_order"]
    print("\n" + "=" * 60)
    print("  OCO — TWO-LEG ORDER RESULT")
    print("=" * 60)
    print(f"  Symbol              : {result['symbol']}")
    print(f"  Side (closing)      : {result['side']}")
    print(f"  Quantity            : {result['quantity']}")
    print()
    print(f"  [Leg 1] TAKE_PROFIT_MARKET")
    print(f"    Order ID          : {tp.get('orderId')}")
    print(f"    Stop (trigger)    : {tp.get('stopPrice')}")
    print(f"    Status            : {tp.get('status')}")
    print()
    print(f"  [Leg 2] STOP_MARKET (stop-loss)")
    print(f"    Order ID          : {sl.get('orderId')}")
    print(f"    Stop (trigger)    : {sl.get('stopPrice')}")
    print(f"    Status            : {sl.get('status')}")
    print("=" * 60)
    print(
        "\n  ✅  OCO placed! Cancel the surviving leg once one fills.\n"
    )


# ─────────────────────────────────────────────────────────────────────────────
# TWAP
# ─────────────────────────────────────────────────────────────────────────────

def place_twap(
    client: BinanceClient,
    symbol: str,
    side: str,
    total_quantity: Decimal,
    slices: int,
    interval_seconds: int,
    dry_run: bool = False,
) -> dict:
    """
    Time-Weighted Average Price execution.

    Splits `total_quantity` into `slices` equal market orders fired every
    `interval_seconds` seconds.

    Args:
        client:             Authenticated BinanceClient.
        symbol:             Trading symbol.
        side:               "BUY" or "SELL".
        total_quantity:     Total quantity to execute.
        slices:             Number of child orders.
        interval_seconds:   Seconds to wait between child orders.
        dry_run:            If True, calculate slices but do not place orders.

    Returns:
        dict with keys: strategy, symbol, side, total_qty, slices,
                        interval_seconds, results (list of per-slice dicts)
    """
    slice_qty = (total_quantity / slices).quantize(Decimal("0.001"), rounding=ROUND_DOWN)
    # Absorb rounding remainder into last slice
    last_qty = total_quantity - slice_qty * (slices - 1)

    logger.info(
        "TWAP | symbol=%s | side=%s | total_qty=%s | slices=%d | interval=%ds | "
        "slice_qty=%s | last_slice_qty=%s%s",
        symbol, side, total_quantity, slices, interval_seconds,
        slice_qty, last_qty, " [DRY RUN]" if dry_run else "",
    )

    results = []

    for i in range(1, slices + 1):
        qty = last_qty if i == slices else slice_qty
        qty_str = format(qty, "f")

        if dry_run:
            logger.info("TWAP [DRY RUN] slice %d/%d | qty=%s", i, slices, qty_str)
            results.append({"slice": i, "qty": qty_str, "dry_run": True})
            if i < slices:
                time.sleep(0)  # no actual wait in dry-run
            continue

        logger.info("TWAP executing slice %d/%d | qty=%s", i, slices, qty_str)
        try:
            resp = client.place_order(
                symbol=symbol,
                side=side,
                order_type="MARKET",
                quantity=qty_str,
            )
            avg_price = resp.get("avgPrice", "N/A")
            executed  = resp.get("executedQty", qty_str)
            logger.info(
                "TWAP slice %d/%d filled | orderId=%s | avgPrice=%s | executedQty=%s",
                i, slices, resp.get("orderId"), avg_price, executed,
            )
            results.append({
                "slice": i,
                "qty": qty_str,
                "order_id": resp.get("orderId"),
                "status": resp.get("status"),
                "avg_price": avg_price,
                "executed_qty": executed,
                "error": None,
            })
        except (BinanceAPIError, RuntimeError) as exc:
            logger.error("TWAP slice %d/%d FAILED: %s", i, slices, exc)
            results.append({
                "slice": i,
                "qty": qty_str,
                "order_id": None,
                "status": "FAILED",
                "avg_price": "N/A",
                "executed_qty": "0",
                "error": str(exc),
            })

        if i < slices:
            logger.info("TWAP waiting %ds before next slice…", interval_seconds)
            time.sleep(interval_seconds)

    successful = sum(1 for r in results if r.get("status") not in (None, "FAILED"))
    logger.info("TWAP complete | %d/%d slices succeeded", successful, slices)

    return {
        "strategy": "TWAP",
        "symbol": symbol,
        "side": side,
        "total_qty": str(total_quantity),
        "slices": slices,
        "interval_seconds": interval_seconds,
        "results": results,
    }


def print_twap_result(result: dict) -> None:
    print("\n" + "=" * 60)
    print("  TWAP — TIME-WEIGHTED AVERAGE PRICE RESULT")
    print("=" * 60)
    print(f"  Symbol     : {result['symbol']}")
    print(f"  Side       : {result['side']}")
    print(f"  Total Qty  : {result['total_qty']}")
    print(f"  Slices     : {result['slices']}")
    print(f"  Interval   : {result['interval_seconds']}s")
    print()
    for r in result["results"]:
        if r.get("dry_run"):
            print(f"  Slice {r['slice']:>2}  [DRY RUN] qty={r['qty']}")
        elif r.get("error"):
            print(f"  Slice {r['slice']:>2}  ❌ FAILED — {r['error']}")
        else:
            print(
                f"  Slice {r['slice']:>2}  ✅ orderId={r['order_id']} | "
                f"avgPrice={r['avg_price']} | executedQty={r['executed_qty']}"
            )
    print("=" * 60)
    ok = sum(1 for r in result["results"] if r.get("status") not in (None, "FAILED") or r.get("dry_run"))
    print(f"\n  ✅  TWAP complete: {ok}/{result['slices']} slices placed.\n")


# ─────────────────────────────────────────────────────────────────────────────
# Grid
# ─────────────────────────────────────────────────────────────────────────────

def place_grid(
    client: BinanceClient,
    symbol: str,
    lower_price: Decimal,
    upper_price: Decimal,
    levels: int,
    qty_per_level: Decimal,
    dry_run: bool = False,
) -> dict:
    """
    Grid trading strategy.

    Divides the [lower_price, upper_price] range into `levels` evenly-spaced
    price points. Places BUY limit orders on the lower half and SELL limit
    orders on the upper half.

    The midpoint acts as the boundary: prices below mid → BUY, above → SELL.
    The midpoint level itself is skipped to avoid ambiguity.

    Args:
        client:         Authenticated BinanceClient.
        symbol:         Trading symbol.
        lower_price:    Bottom of the grid range.
        upper_price:    Top of the grid range.
        levels:         Total number of price levels (must be ≥ 2).
        qty_per_level:  Quantity placed at each grid level.
        dry_run:        If True, calculate the grid but don't place orders.

    Returns:
        dict with keys: strategy, symbol, grid_levels (list), results (list)
    """
    if levels < 2:
        raise ValueError("Grid levels must be at least 2.")
    if lower_price >= upper_price:
        raise ValueError("lower_price must be less than upper_price.")

    step = (upper_price - lower_price) / (levels - 1)
    prices = [lower_price + step * i for i in range(levels)]
    mid    = (upper_price + lower_price) / 2

    grid_levels = []
    for p in prices:
        side = "BUY" if p < mid else "SELL"
        grid_levels.append({"price": p, "side": side})

    logger.info(
        "Grid | symbol=%s | lower=%s | upper=%s | levels=%d | qty_per_level=%s | "
        "step=%s%s",
        symbol, lower_price, upper_price, levels,
        qty_per_level, round(step, 2), " [DRY RUN]" if dry_run else "",
    )

    results = []

    for idx, level in enumerate(grid_levels, start=1):
        price_str = _fmt_price(level["price"])
        qty_str   = _fmt_qty(qty_per_level)
        side      = level["side"]

        if dry_run:
            logger.info(
                "Grid [DRY RUN] level %d/%d | side=%s | price=%s | qty=%s",
                idx, levels, side, price_str, qty_str,
            )
            results.append({
                "level": idx, "side": side,
                "price": price_str, "qty": qty_str, "dry_run": True,
            })
            continue

        logger.info(
            "Grid placing level %d/%d | side=%s | price=%s | qty=%s",
            idx, levels, side, price_str, qty_str,
        )
        try:
            resp = client.place_order(
                symbol=symbol,
                side=side,
                order_type="LIMIT",
                quantity=qty_str,
                price=price_str,
            )
            logger.info(
                "Grid level %d/%d placed | orderId=%s | status=%s",
                idx, levels, resp.get("orderId"), resp.get("status"),
            )
            results.append({
                "level": idx,
                "side": side,
                "price": price_str,
                "qty": qty_str,
                "order_id": resp.get("orderId"),
                "status": resp.get("status"),
                "error": None,
            })
        except (BinanceAPIError, RuntimeError) as exc:
            logger.error("Grid level %d/%d FAILED: %s", idx, levels, exc)
            results.append({
                "level": idx,
                "side": side,
                "price": price_str,
                "qty": qty_str,
                "order_id": None,
                "status": "FAILED",
                "error": str(exc),
            })

    successful = sum(1 for r in results if r.get("status") not in (None, "FAILED"))
    logger.info("Grid complete | %d/%d levels placed", successful, levels)

    return {
        "strategy": "GRID",
        "symbol": symbol,
        "lower_price": str(lower_price),
        "upper_price": str(upper_price),
        "levels": levels,
        "qty_per_level": str(qty_per_level),
        "results": results,
    }


def print_grid_result(result: dict) -> None:
    print("\n" + "=" * 65)
    print("  GRID TRADING RESULT")
    print("=" * 65)
    print(f"  Symbol         : {result['symbol']}")
    print(f"  Price Range    : {result['lower_price']}  →  {result['upper_price']}")
    print(f"  Levels         : {result['levels']}")
    print(f"  Qty / Level    : {result['qty_per_level']}")
    print()
    print(f"  {'#':>3}  {'Side':<5}  {'Price':>12}  {'Qty':>10}  {'Order ID':>12}  Status")
    print(f"  {'-'*3}  {'-'*5}  {'-'*12}  {'-'*10}  {'-'*12}  ------")
    for r in result["results"]:
        if r.get("dry_run"):
            tag = "DRY RUN"
            oid = "-"
        elif r.get("error"):
            tag = f"❌ FAILED"
            oid = "-"
        else:
            tag = r.get("status", "")
            oid = str(r.get("order_id", "-"))
        print(
            f"  {r['level']:>3}  {r['side']:<5}  {r['price']:>12}  "
            f"{r['qty']:>10}  {oid:>12}  {tag}"
        )
    print("=" * 65)
    ok = sum(1 for r in result["results"] if r.get("status") not in (None, "FAILED") or r.get("dry_run"))
    print(f"\n  ✅  Grid complete: {ok}/{result['levels']} levels placed.\n")
