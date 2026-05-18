import logging
from typing import Optional

import ccxt.async_support as ccxt

from config.settings import TradingSettings
from core.exceptions import OrderExecutionError

logger = logging.getLogger(__name__)


class ExchangeAdapter:
    def __init__(self, settings: TradingSettings | None = None):
        self._settings = settings or TradingSettings()
        self._exchange: Optional[ccxt.Exchange] = None

    async def connect(self, api_key: str, api_secret: str, passphrase: str = "") -> None:
        exchange_class = getattr(ccxt, self._settings.exchange_id)
        config = {
            "apiKey": api_key,
            "secret": api_secret,
            "sandbox": self._settings.exchange_sandbox,
            "enableRateLimit": True,
            "options": {"defaultType": self._settings.exchange_default_type},
        }
        if passphrase:
            config["password"] = passphrase
        if self._settings.exchange_proxy:
            config["proxies"] = {
                "http": self._settings.exchange_proxy,
                "https": self._settings.exchange_proxy,
            }
            config["aiohttp_proxy"] = self._settings.exchange_proxy
        if self._settings.exchange_sandbox and self._settings.exchange_id == "okx":
            config["headers"] = {"x-simulated-trading": "1"}

        self._exchange = exchange_class(config)
        await self._exchange.load_markets()
        logger.info(f"Connected to {self._settings.exchange_id} (sandbox={self._settings.exchange_sandbox})")

    async def fetch_ohlcv(self, symbol: str, timeframe: str, since: int | None = None, limit: int = 100) -> list:
        return await self._exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)

    async def fetch_balance(self) -> dict:
        return await self._exchange.fetch_balance()

    async def fetch_positions(self, symbols: list[str] | None = None) -> list:
        return await self._exchange.fetch_positions(symbols)

    async def fetch_ticker(self, symbol: str) -> dict:
        return await self._exchange.fetch_ticker(symbol)

    async def fetch_open_orders(self, symbol: str) -> list:
        """Fetch all open (unfilled) orders for a symbol."""
        return await self._exchange.fetch_open_orders(symbol)

    async def fetch_order_status(self, order_id: str, symbol: str) -> dict:
        """Fetch status of a specific order by ID."""
        return await self._exchange.fetch_order(order_id, symbol)

    async def create_market_order(
        self,
        symbol: str,
        side: str,
        amount: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        pos_side: str | None = None,
        reduce_only: bool = False,
    ) -> dict:
        try:
            params: dict = {}
            if pos_side:
                params["posSide"] = pos_side
            if reduce_only:
                params["reduceOnly"] = True

            if self._exchange.has.get("createOrderWithTakeProfitAndStopLoss"):
                if stop_loss:
                    params["stopLoss"] = {"triggerPrice": stop_loss, "type": "market"}
                if take_profit:
                    params["takeProfit"] = {"triggerPrice": take_profit, "type": "limit", "price": take_profit}
                order = await self._exchange.create_order(
                    symbol=symbol,
                    type="market",
                    side=side,
                    amount=amount,
                    params=params,
                )
            else:
                order = await self._exchange.create_order(symbol, "market", side, amount, params)
                if stop_loss:
                    sl_side = "sell" if side == "buy" else "buy"
                    sl_params = {"stopPrice": stop_loss}
                    if pos_side:
                        sl_params["posSide"] = pos_side
                    await self._exchange.create_order(symbol, "stop_market", sl_side, amount, params=sl_params)
                if take_profit:
                    tp_side = "sell" if side == "buy" else "buy"
                    tp_params = {"stopPrice": take_profit}
                    if pos_side:
                        tp_params["posSide"] = pos_side
                    await self._exchange.create_order(symbol, "take_profit_market", tp_side, amount, params=tp_params)
            return order
        except ccxt.InsufficientFunds:
            raise OrderExecutionError("Insufficient balance for trade")
        except ccxt.NetworkError as e:
            raise OrderExecutionError(f"Network error: {e}")
        except ccxt.ExchangeError as e:
            raise OrderExecutionError(f"Exchange error: {e}")

    async def cancel_order(self, order_id: str, symbol: str) -> dict:
        return await self._exchange.cancel_order(order_id, symbol)

    async def set_leverage(self, leverage: int, symbol: str) -> None:
        try:
            await self._exchange.set_leverage(leverage, symbol)
        except Exception as e:
            logger.warning(f"Failed to set leverage for {symbol}: {e}")

    @property
    def exchange(self) -> ccxt.Exchange:
        return self._exchange

    @property
    def rate_limit(self) -> float:
        return self._exchange.rateLimit if self._exchange else 100

    async def close(self) -> None:
        if self._exchange:
            await self._exchange.close()
            self._exchange = None
