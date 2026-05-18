import ccxt.async_support as ccxt

from config.settings import TradingSettings
from security.secrets import SecretsManager


async def create_exchange(settings: TradingSettings | None = None) -> ccxt.Exchange:
    settings = settings or TradingSettings()
    exchange_id = settings.exchange_id

    api_key = SecretsManager.get(f"{exchange_id}_api_key")
    api_secret = SecretsManager.get(f"{exchange_id}_api_secret")
    passphrase = SecretsManager.get(f"{exchange_id}_passphrase")

    exchange_class = getattr(ccxt, exchange_id)
    config = {
        "apiKey": api_key,
        "secret": api_secret,
        "password": passphrase,
        "sandbox": settings.exchange_sandbox,
        "enableRateLimit": True,
        "options": {"defaultType": settings.exchange_default_type},
    }
    if settings.exchange_proxy:
        config["proxies"] = {
            "http": settings.exchange_proxy,
            "https": settings.exchange_proxy,
        }
        config["aiohttp_proxy"] = settings.exchange_proxy

    exchange = exchange_class(config)

    return exchange
