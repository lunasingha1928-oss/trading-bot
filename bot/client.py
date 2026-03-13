"""
Binance REST client — supports both:
  - Futures Testnet : https://testnet.binancefuture.com  (FAPI  /fapi/v1/)
  - Spot Testnet    : https://testnet.binance.vision     (SAPI  /api/v3/)

The correct API prefix is detected automatically from the base URL.
"""

import hashlib
import hmac
import logging
import time
from typing import Any, Optional
from urllib.parse import urlencode

import requests

logger = logging.getLogger("trading_bot.client")

BASE_URL_FUTURES = "https://testnet.binancefuture.com"
BASE_URL_SPOT    = "https://testnet.binance.vision"
RECV_WINDOW = 5000


class BinanceAPIError(Exception):
    """Raised when the Binance API returns an error response."""

    def __init__(self, code: int, message: str, http_status: int = 0):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"Binance API error {code}: {message} (HTTP {http_status})")


class BinanceClient:
    """
    Unified Binance client for Futures and Spot testnets.

    Pass base_url=https://testnet.binancefuture.com  → uses /fapi/v1/ endpoints
    Pass base_url=https://testnet.binance.vision     → uses /api/v3/  endpoints
    """

    def __init__(self, api_key: str, api_secret: str, base_url: str = BASE_URL_FUTURES):
        if not api_key or not api_secret:
            raise ValueError("API key and secret must not be empty.")
        self._api_key    = api_key
        self._api_secret = api_secret
        self._base_url   = base_url.rstrip("/")

        # Auto-detect which API family to use
        self._is_spot = "binance.vision" in self._base_url
        self._prefix  = "/api/v3" if self._is_spot else "/fapi/v1"
        self._mode    = "SPOT" if self._is_spot else "FUTURES"

        self._session = requests.Session()
        self._session.headers.update({
            "X-MBX-APIKEY": self._api_key,
            "Content-Type": "application/x-www-form-urlencoded",
        })
        logger.info(
            "BinanceClient initialised | mode=%s | base_url=%s",
            self._mode, self._base_url,
        )

    # ── internal helpers ────────────────────────────────────────────────────

    def _timestamp(self) -> int:
        return int(time.time() * 1000)

    def _sign(self, params: dict) -> str:
        qs = urlencode(params)
        return hmac.new(
            self._api_secret.encode("utf-8"),
            qs.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _build_signed_params(self, params: dict) -> dict:
        params["timestamp"]  = self._timestamp()
        params["recvWindow"] = RECV_WINDOW
        params["signature"]  = self._sign(params)
        return params

    def _handle_response(self, response: requests.Response) -> Any:
        logger.debug(
            "Response | status=%s | url=%s | body=%s",
            response.status_code, response.url, response.text[:2000],
        )
        try:
            data = response.json()
        except ValueError:
            raise RuntimeError(
                f"Non-JSON response (HTTP {response.status_code}): {response.text[:500]}"
            )
        if not response.ok:
            code = data.get("code", response.status_code)
            msg  = data.get("msg", response.text)
            raise BinanceAPIError(code=code, message=msg, http_status=response.status_code)
        if isinstance(data, dict) and "code" in data and int(data["code"]) < 0:
            raise BinanceAPIError(
                code=int(data["code"]),
                message=data.get("msg", "Unknown error"),
                http_status=response.status_code,
            )
        return data

    def _url(self, path: str) -> str:
        """Build full URL using the correct API prefix."""
        return f"{self._base_url}{self._prefix}{path}"

    # ── public API ──────────────────────────────────────────────────────────

    def get_server_time(self) -> int:
        try:
            resp = self._session.get(self._url("/time"), timeout=10)
            return resp.json()["serverTime"]
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error fetching server time: {exc}") from exc

    def get_exchange_info(self, symbol: Optional[str] = None) -> dict:
        params = {"symbol": symbol} if symbol else {}
        try:
            resp = self._session.get(self._url("/exchangeInfo"), params=params, timeout=15)
            return self._handle_response(resp)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}") from exc

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: str,
        price: Optional[str] = None,
        stop_price: Optional[str] = None,
        time_in_force: str = "GTC",
    ) -> dict:
        """
        Place a new order. Works for both Spot and Futures testnets.
        The Spot testnet does not support STOP_MARKET — use STOP_LOSS_LIMIT instead.
        """
        params: dict = {
            "symbol":   symbol,
            "side":     side,
            "type":     order_type,
            "quantity": quantity,
        }

        if order_type == "LIMIT":
            params["price"]       = price
            params["timeInForce"] = time_in_force

        if order_type == "STOP_MARKET" and not self._is_spot:
            params["stopPrice"] = stop_price

        # Spot testnet: STOP_MARKET → STOP_LOSS_LIMIT (requires price + stopPrice)
        if order_type == "STOP_MARKET" and self._is_spot:
            params["type"]        = "STOP_LOSS_LIMIT"
            params["stopPrice"]   = stop_price
            params["price"]       = stop_price   # limit price = stop price
            params["timeInForce"] = "GTC"

        signed = self._build_signed_params(params)
        logger.debug(
            "POST %s/order | params=%s",
            self._prefix,
            {k: v for k, v in signed.items() if k != "signature"},
        )
        try:
            resp = self._session.post(self._url("/order"), data=signed, timeout=15)
            return self._handle_response(resp)
        except requests.Timeout:
            raise RuntimeError("Request timed out while placing order.")
        except requests.ConnectionError as exc:
            raise RuntimeError(f"Connection error: {exc}") from exc

    def get_order(self, symbol: str, order_id: int) -> dict:
        params = self._build_signed_params({"symbol": symbol, "orderId": order_id})
        try:
            resp = self._session.get(self._url("/order"), params=params, timeout=10)
            return self._handle_response(resp)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}") from exc

    def cancel_order(self, symbol: str, order_id: int) -> dict:
        params = self._build_signed_params({"symbol": symbol, "orderId": order_id})
        logger.debug("DELETE %s/order | orderId=%s", self._prefix, order_id)
        try:
            resp = self._session.delete(self._url("/order"), params=params, timeout=10)
            return self._handle_response(resp)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error cancelling order: {exc}") from exc

    def place_take_profit_market(
        self,
        symbol: str,
        side: str,
        quantity: str,
        stop_price: str,
    ) -> dict:
        """
        Take-profit order.
        Futures → TAKE_PROFIT_MARKET
        Spot    → TAKE_PROFIT_LIMIT (requires a limit price; we use stop_price as limit)
        """
        if self._is_spot:
            params = self._build_signed_params({
                "symbol":      symbol,
                "side":        side,
                "type":        "TAKE_PROFIT_LIMIT",
                "quantity":    quantity,
                "stopPrice":   stop_price,
                "price":       stop_price,
                "timeInForce": "GTC",
            })
        else:
            params = self._build_signed_params({
                "symbol":      symbol,
                "side":        side,
                "type":        "TAKE_PROFIT_MARKET",
                "quantity":    quantity,
                "stopPrice":   stop_price,
                "workingType": "MARK_PRICE",
            })

        logger.debug("POST take-profit order | stopPrice=%s", stop_price)
        try:
            resp = self._session.post(self._url("/order"), data=params, timeout=15)
            return self._handle_response(resp)
        except requests.Timeout:
            raise RuntimeError("Request timed out placing take-profit order.")
        except requests.ConnectionError as exc:
            raise RuntimeError(f"Connection error: {exc}") from exc

    def get_open_orders(self, symbol: str) -> list:
        params = self._build_signed_params({"symbol": symbol})
        try:
            resp = self._session.get(self._url("/openOrders"), params=params, timeout=10)
            return self._handle_response(resp)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}") from exc

    def get_account(self) -> dict:
        """Return account details (balances / positions)."""
        # Futures uses /fapi/v2/account; Spot uses /api/v3/account
        path = "/account"
        if not self._is_spot:
            # Override prefix for futures account endpoint (v2)
            url = f"{self._base_url}/fapi/v2{path}"
        else:
            url = self._url(path)

        params = self._build_signed_params({})
        try:
            resp = self._session.get(url, params=params, timeout=10)
            return self._handle_response(resp)
        except requests.RequestException as exc:
            raise RuntimeError(f"Network error: {exc}") from exc