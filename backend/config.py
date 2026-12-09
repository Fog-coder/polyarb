from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Polymarket
    polymarket_api_key: Optional[str] = None
    polymarket_api_secret: Optional[str] = None
    polymarket_api_passphrase: Optional[str] = None
    polymarket_wallet_address: Optional[str] = None
    polymarket_funder_address: Optional[str] = None
    polymarket_private_key: Optional[str] = None
    polymarket_signature_type: int = 1

    # Polygon
    polygon_rpc_url: str = "https://polygon-rpc.com"
    chain_id: int = 137

    # Telegram
    telegram_bot_token: Optional[str] = None
    telegram_admin_chat_id: Optional[str] = None

    # API server (localhost by default: the API has no auth, don't expose it)
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # Database
    database_url: str = "sqlite:///./db/app.db"

    # Operational params
    min_edge_net: float = 0.005
    min_edge_gross: float = 0.010
    min_market_volume_usd: float = 5000
    min_time_to_resolution_hours: int = 0  # Disabled: exit engine handles early exit
    trade_size_usdc: float = 50
    leg1_timeout_seconds: int = 3
    max_open_orders: int = 3
    max_open_positions: int = 5
    slippage_buffer: float = 0.003  # extra margin per bundle on top of taker fees
    bot_mode: str = "semi_auto"
    simulation: bool = True

    # Risk limits
    max_capital_locked_usdc: float = 500
    daily_loss_limit_usdc: float = 30
    max_trades_per_day: int = 20

    # Scanner
    scan_interval_seconds: int = 2
    max_markets_per_scan: int = 100

    # Early Exit (Rebalance)
    early_exit_enabled: bool = True
    min_early_exit_profit_percent: float = 0.005


settings = Settings()
