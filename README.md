# Trading Bot — Binance Futures Testnet (USDT-M)

A clean, production-ready Python CLI for placing orders on the Binance Futures Testnet.
Supports **MARKET**, **LIMIT**, **STOP_MARKET**, **OCO**, **TWAP**, and **Grid** orders.

---

## Project Structure

```
trading_bot/
├── bot/
│   ├── __init__.py
│   ├── client.py            # Binance REST client (auth, signing, HTTP)
│   ├── orders.py            # Single-order placement + output formatting
│   ├── advanced_orders.py   # OCO, TWAP, Grid strategies
│   ├── validators.py        # Input validation for all order types
│   └── logging_config.py    # File + console logging setup
├── cli.py                   # CLI entry point (argparse subcommands)
├── logs/                    # Log files (auto-created)
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Get Testnet Credentials

1. Visit [https://testnet.binancefuture.com](https://testnet.binancefuture.com)
2. Sign in with your GitHub account
3. Go to **API Key** → Generate a new key pair
4. Copy your **API Key** and **Secret Key**

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

> Python 3.8+ required. Only external dependency is `requests`.

### 3. Set Environment Variables

```bash
# Linux / macOS
export BINANCE_API_KEY="your_api_key_here"
export BINANCE_API_SECRET="your_api_secret_here"

# Windows (PowerShell)
$env:BINANCE_API_KEY = "your_api_key_here"
$env:BINANCE_API_SECRET = "your_api_secret_here"
```

---

## How to Run

The CLI uses **subcommands**. Run `python cli.py --help` or `python cli.py <cmd> --help` for full usage.

---

### `order` — Single order (MARKET / LIMIT / STOP_MARKET)

```bash
# Market BUY
python cli.py order --symbol BTCUSDT --side BUY --type MARKET --qty 0.01

# Limit SELL
python cli.py order --symbol BTCUSDT --side SELL --type LIMIT --qty 0.01 --price 85000

# Stop-Market BUY (triggers market buy when price hits 79000)
python cli.py order --symbol BTCUSDT --side BUY --type STOP_MARKET --qty 0.01 --stop-price 79000
```

---

### `oco` — One-Cancels-the-Other

Places two conditional orders simultaneously:
- **TAKE_PROFIT_MARKET** — fires when price reaches your take-profit level
- **STOP_MARKET** — fires when price reaches your stop-loss level

> ⚠️  Binance Futures does not natively cancel the other leg. Cancel it manually (or via a monitoring script) once one leg fills.

```bash
# Close a long: take profit at 87000, stop loss at 78000
python cli.py oco --symbol BTCUSDT --side SELL --qty 0.01 \
    --take-profit 87000 --stop-loss 78000

# Close a short: take profit at 78000, stop loss at 87000
python cli.py oco --symbol BTCUSDT --side BUY --qty 0.01 \
    --take-profit 78000 --stop-loss 87000
```

Validation rules enforced:
- SELL OCO: take-profit **must be above** stop-loss
- BUY OCO: take-profit **must be below** stop-loss

---

### `twap` — Time-Weighted Average Price

Splits total quantity into N equal **market orders** fired every `--interval` seconds.  
Use `--dry-run` to preview slice sizes without placing real orders.

```bash
# Buy 0.10 BTC in 5 slices, 60 seconds apart
python cli.py twap --symbol BTCUSDT --side BUY \
    --qty 0.10 --slices 5 --interval 60

# Preview without placing orders
python cli.py twap --symbol BTCUSDT --side BUY \
    --qty 0.10 --slices 5 --interval 60 --dry-run
```

Limits: 1–100 slices, interval ≥ 0 seconds.

---

### `grid` — Grid Trading

Places BUY limit orders below the midpoint and SELL limit orders above, evenly
spaced across the price range `[--lower, --upper]`.  
Use `--dry-run` to preview the grid layout without placing real orders.

```bash
# 6 levels between 78000–88000, 0.01 BTC per level
python cli.py grid --symbol BTCUSDT \
    --lower 78000 --upper 88000 --levels 6 --qty-per-level 0.01

# Preview grid layout
python cli.py grid --symbol BTCUSDT \
    --lower 78000 --upper 88000 --levels 6 --qty-per-level 0.01 --dry-run
```

Limits: 2–50 levels. Levels are split evenly; prices below mid → BUY, above mid → SELL.

---

## Sample Output

### Grid (6 levels, dry-run)

```
=================================================================
  GRID TRADING RESULT
=================================================================
  Symbol         : BTCUSDT
  Price Range    : 78000  →  88000
  Levels         : 6
  Qty / Level    : 0.01

    #  Side          Price         Qty      Order ID  Status
  ---  -----  ------------  ----------  ------------  ------
    1  BUY        78000.00       0.010             -  DRY RUN
    2  BUY        80000.00       0.010             -  DRY RUN
    3  BUY        82000.00       0.010             -  DRY RUN
    4  SELL       84000.00       0.010             -  DRY RUN
    5  SELL       86000.00       0.010             -  DRY RUN
    6  SELL       88000.00       0.010             -  DRY RUN
=================================================================

  ✅  Grid complete: 6/6 levels placed.
```

---

## Logging

Logs are written to `logs/trading_bot_YYYYMMDD.log`.

| Handler | Level | Content |
|---------|-------|---------|
| File    | DEBUG | Full request params, raw API response bodies |
| Console | INFO  | Clean one-line summaries per event |

Log format:
```
2025-03-13 11:35:00 | INFO     | trading_bot.advanced | Grid placing level 1/6 | side=BUY | price=78000.00 | qty=0.010
```

---

## Error Handling

| Scenario | Behaviour |
|---|---|
| Missing credentials | Error before any API call; exit code 1 |
| Invalid inputs | Validation error with descriptive message |
| OCO direction mismatch | Caught and explained (e.g. TP must be > SL for SELL) |
| Binance API error | Code + message displayed; full detail in log |
| Network timeout | Descriptive error message |
| TWAP partial failure | Failed slices logged; successful ones reported |
| Grid partial failure | Failed levels logged; rest continue |

---

## Assumptions

- Testnet base URL: `https://testnet.binancefuture.com`
- All orders use one-way position mode (`positionSide=BOTH` implied)
- Limit orders default to `timeInForce=GTC`
- OCO: the two legs are independent; leg cancellation is the caller's responsibility
- TWAP: `--interval 0` is valid (useful for testing / immediate batch execution)
- Grid midpoint = `(upper + lower) / 2`; levels at exactly the midpoint are assigned to SELL
- Quantity/price formatting uses `ROUND_DOWN` to avoid over-ordering

---

## Dependencies

```
requests>=2.31.0
```

No third-party Binance SDK — all communication is via signed REST calls.
