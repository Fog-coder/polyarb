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

    # Database
    #
    # Two-database split (see docs/tmpfs-setup.md):
    #   - cold DB: Position, Order, Setting -> SD card, WAL mode, durable.
    #   - hot DB:  Log, Opportunity, Market -> tmpfs / RAM, disposable.
    #
    # `database_url` is kept for backward compatibility: if `cold_database_url`
    # is not set it is used as the cold DB URL, so existing installs need no
    # migration.
    database_url: str = "sqlite:///./db/app.db"
    cold_database_url: Optional[str] = None
    # Empty -> auto-resolved in backend.database:
    #   sqlite:////dev/shm/arb_bot/hot.db when /dev/shm exists, else ./db/hot.db
    hot_database_url: Optional[str] = None

    # Operational params
    min_edge_net: float = 0.005
    min_edge_gross: float = 0.010
    min_market_volume_usd: float = 5000
    min_time_to_resolution_hours: int = 0  # Disabled: exit engine handles early exit
    trade_size_usdc: float = 50
    leg1_timeout_seconds: int = 3
    max_open_orders: int = 3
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
