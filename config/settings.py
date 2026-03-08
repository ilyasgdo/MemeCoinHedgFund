"""
Centralized configuration loaded from environment variables / .env file.
Uses pydantic-settings for typed, validated config.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ─── Simulation ───
    INITIAL_BALANCE: float = 10_000.0
    SLIPPAGE_PCT: float = 1.0        # default slippage percentage
    GAS_FEE_USD: float = 0.01        # per-transaction gas fee in USD

    # ─── Scanner ───
    DEXSCREENER_BASE_URL: str = "https://api.dexscreener.com"
    GOPLUS_BASE_URL: str = "https://api.gopluslabs.io"
    SCAN_INTERVAL_SEC: int = 5  # V2: Reduced from 15 to 5 for faster scans
    TARGET_CHAIN: str = "solana"      # "solana" or "ethereum"

    # ─── Dashboard ───
    DASHBOARD_HOST: str = "127.0.0.1"
    DASHBOARD_PORT: int = 8050

    # ─── Logging ───
    LOG_LEVEL: str = "INFO"


# Singleton instance used across the application
settings = Settings()
