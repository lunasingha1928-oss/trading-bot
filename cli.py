#!/usr/bin/env python3
"""
Trading Bot CLI — Binance Futures Testnet (USDT-M)

Subcommands:
  order   — Place a single MARKET, LIMIT, or STOP_MARKET order
  oco     — Place an OCO (take-profit + stop-loss pair)
  twap    — Execute a TWAP (time-sliced market orders)
  grid    — Deploy a price-grid of limit orders

Set credentials via environment variables:
  export BINANCE_API_KEY="..."
  export BINANCE_API_SECRET="..."

Quick examples:
  python cli.py order --symbol BTCUSDT --side BUY  --type MARKET     --qty 0.01
  python cli.py order --symbol BTCUSDT --side SELL --type LIMIT       --qty 0.01 --price 85000
  python cli.py oco   --symbol BTCUSDT --side SELL --qty 0.01 --take-profit 87000 --stop-loss 78000
  python cli.py twap  --symbol BTCUSDT --side BUY  --qty 0.10 --slices 5 --interval 60
  python cli.py grid  --symbol BTCUSDT --lower 78000 --upper 88000 --levels 6 --qty-per-level 0.01
"""

import argparse
import os
import sys

from bot.client import BinanceClient, BinanceAPIError
from bot.logging_config import setup_logging
from bot.orders import place_order, print_order_result, print_order_summary
from bot.advanced_orders import (
    place_oco, print_oco_result,
    place_twap, print_twap_result,
    place_grid, print_grid_result,
)
from bot.validators import validate_all, validate_oco, validate_twap, validate_grid


def _add_common_args(p):
    creds = p.add_argument_group("API credentials (prefer env vars)")
    creds.add_argument("--api-key",    metavar="KEY",    default=None)
    creds.add_argument("--api-secret", metavar="SECRET", default=None)
    misc = p.add_argument_group("Logging / connection")
    misc.add_argument("--log-dir",   default="logs", metavar="DIR")
    misc.add_argument("--log-level", default="INFO",
                      choices=["DEBUG", "INFO", "WARNING", "ERROR"], type=str.upper)
    misc.add_argument("--base-url",  default="https://testnet.binance.vision", metavar="URL")
    misc.add_argument("--dry-run",   action="store_true",
                      help="Validate and log without placing real orders (TWAP/Grid only)")


def _resolve_client(args, logger):
    api_key    = args.api_key    or os.environ.get("BINANCE_API_KEY", "")
    api_secret = args.api_secret or os.environ.get("BINANCE_API_SECRET", "")
    if not api_key or not api_secret:
        logger.error("API credentials not found.")
        print("\n  Error: set BINANCE_API_KEY + BINANCE_API_SECRET, or pass --api-key/--api-secret.\n")
        return None
    try:
        return BinanceClient(api_key=api_key, api_secret=api_secret, base_url=args.base_url)
    except ValueError as exc:
        logger.error("Client init failed: %s", exc)
        print(f"\n  {exc}\n")
        return None


def cmd_order(args):
    logger = setup_logging(log_dir=args.log_dir, log_level=args.log_level)
    try:
        validated = validate_all(symbol=args.symbol, side=args.side, order_type=args.type,
                                 quantity=args.qty, price=args.price, stop_price=args.stop_price)
    except ValueError as exc:
        logger.error("Validation: %s", exc); print(f"\n  {exc}\n"); return 1

    print_order_summary(validated)
    client = _resolve_client(args, logger)
    if client is None: return 1

    try:
        result = place_order(client=client, symbol=validated["symbol"],
                             side=validated["side"], order_type=validated["order_type"],
                             quantity=validated["quantity"], price=validated["price"],
                             stop_price=validated["stop_price"])
    except Exception as exc:
        logger.error("Order failed: %s", exc); print(f"\n  {exc}\n"); return 1

    print_order_result(result)
    return 0


def cmd_oco(args):
    logger = setup_logging(log_dir=args.log_dir, log_level=args.log_level)
    try:
        validated = validate_oco(symbol=args.symbol, side=args.side, quantity=args.qty,
                                 take_profit=str(args.take_profit), stop_loss=str(args.stop_loss))
    except ValueError as exc:
        logger.error("OCO validation: %s", exc); print(f"\n  {exc}\n"); return 1

    print("\n" + "="*60 + "\n  OCO ORDER REQUEST\n" + "="*60)
    print(f"  Symbol        : {validated['symbol']}")
    print(f"  Side          : {validated['side']}")
    print(f"  Quantity      : {validated['quantity']}")
    print(f"  Take-profit ▲ : {validated['take_profit_price']}")
    print(f"  Stop-loss   ▼ : {validated['stop_loss_price']}")
    print("="*60)

    client = _resolve_client(args, logger)
    if client is None: return 1

    try:
        result = place_oco(client=client, symbol=validated["symbol"], side=validated["side"],
                           quantity=validated["quantity"],
                           take_profit_price=validated["take_profit_price"],
                           stop_loss_price=validated["stop_loss_price"])
    except Exception as exc:
        logger.error("OCO failed: %s", exc); print(f"\n  {exc}\n"); return 1

    print_oco_result(result)
    return 0


def cmd_twap(args):
    logger = setup_logging(log_dir=args.log_dir, log_level=args.log_level)
    try:
        validated = validate_twap(symbol=args.symbol, side=args.side, total_quantity=args.qty,
                                  slices=str(args.slices), interval=str(args.interval))
    except ValueError as exc:
        logger.error("TWAP validation: %s", exc); print(f"\n  {exc}\n"); return 1

    print("\n" + "="*60 + "\n  TWAP ORDER REQUEST\n" + "="*60)
    print(f"  Symbol    : {validated['symbol']}")
    print(f"  Side      : {validated['side']}")
    print(f"  Total Qty : {validated['total_quantity']}")
    print(f"  Slices    : {validated['slices']}")
    print(f"  Interval  : {validated['interval_seconds']}s")
    if args.dry_run: print(f"  Mode      : DRY RUN")
    print("="*60)

    client = _resolve_client(args, logger)
    if client is None: return 1

    try:
        result = place_twap(client=client, symbol=validated["symbol"], side=validated["side"],
                            total_quantity=validated["total_quantity"], slices=validated["slices"],
                            interval_seconds=validated["interval_seconds"], dry_run=args.dry_run)
    except Exception as exc:
        logger.error("TWAP failed: %s", exc); print(f"\n {exc}\n"); return 1

    print_twap_result(result)
    return 0


def cmd_grid(args):
    logger = setup_logging(log_dir=args.log_dir, log_level=args.log_level)
    try:
        validated = validate_grid(symbol=args.symbol, lower=str(args.lower),
                                  upper=str(args.upper), levels=str(args.levels),
                                  qty_per_level=str(args.qty_per_level))
    except ValueError as exc:
        logger.error("Grid validation: %s", exc); print(f"\n  {exc}\n"); return 1

    print("\n" + "="*60 + "\n  GRID ORDER REQUEST\n" + "="*60)
    print(f"  Symbol      : {validated['symbol']}")
    print(f"  Range       : {validated['lower_price']}  →  {validated['upper_price']}")
    print(f"  Levels      : {validated['levels']}")
    print(f"  Qty / Level : {validated['qty_per_level']}")
    if args.dry_run: print(f"  Mode        : DRY RUN")
    print("="*60)

    client = _resolve_client(args, logger)
    if client is None: return 1

    try:
        result = place_grid(client=client, symbol=validated["symbol"],
                            lower_price=validated["lower_price"],
                            upper_price=validated["upper_price"],
                            levels=validated["levels"],
                            qty_per_level=validated["qty_per_level"],
                            dry_run=args.dry_run)
    except Exception as exc:
        logger.error("Grid failed: %s", exc); print(f"\n  {exc}\n"); return 1

    print_grid_result(result)
    return 0


def build_parser():
    root = argparse.ArgumentParser(
        prog="trading_bot",
        description="Binance Futures Testnet trading bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = root.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    # order
    p = sub.add_parser("order", help="Place a MARKET / LIMIT / STOP_MARKET order")
    _add_common_args(p)
    g = p.add_argument_group("Order parameters")
    g.add_argument("--symbol", "-s", required=True)
    g.add_argument("--side",         required=True, choices=["BUY","SELL"], type=str.upper)
    g.add_argument("--type",  "-t",  dest="type", required=True,
                   choices=["MARKET","LIMIT","STOP_MARKET"], type=str.upper)
    g.add_argument("--qty",   "-q",  dest="qty", required=True)
    g.add_argument("--price", "-p",  default=None)
    g.add_argument("--stop-price",   default=None)
    p.set_defaults(func=cmd_order)

    # oco
    p = sub.add_parser("oco", help="Place an OCO (take-profit + stop-loss pair)")
    _add_common_args(p)
    g = p.add_argument_group("OCO parameters")
    g.add_argument("--symbol",      "-s", required=True)
    g.add_argument("--side",              required=True, choices=["BUY","SELL"], type=str.upper,
                   help="SELL to close a long, BUY to close a short")
    g.add_argument("--qty",         "-q", dest="qty", required=True)
    g.add_argument("--take-profit",       required=True, type=float)
    g.add_argument("--stop-loss",         required=True, type=float)
    p.set_defaults(func=cmd_oco)

    # twap
    p = sub.add_parser("twap", help="Execute TWAP (time-sliced market orders)")
    _add_common_args(p)
    g = p.add_argument_group("TWAP parameters")
    g.add_argument("--symbol",   "-s", required=True)
    g.add_argument("--side",          required=True, choices=["BUY","SELL"], type=str.upper)
    g.add_argument("--qty",      "-q", dest="qty", required=True)
    g.add_argument("--slices",        required=True, type=int, help="Number of child orders")
    g.add_argument("--interval",      required=True, type=int, help="Seconds between slices")
    p.set_defaults(func=cmd_twap)

    # grid
    p = sub.add_parser("grid", help="Deploy a price-grid of limit orders")
    _add_common_args(p)
    g = p.add_argument_group("Grid parameters")
    g.add_argument("--symbol",        "-s", required=True)
    g.add_argument("--lower",               required=True, type=float, help="Bottom of grid range")
    g.add_argument("--upper",               required=True, type=float, help="Top of grid range")
    g.add_argument("--levels",              required=True, type=int,   help="Number of price levels (2-50)")
    g.add_argument("--qty-per-level", "-q", required=True, type=float, help="Qty per level")
    p.set_defaults(func=cmd_grid)

    return root


def main():
    parser = build_parser()
    args   = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
