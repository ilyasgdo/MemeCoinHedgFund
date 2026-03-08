"""
Abstract base class for all trading strategies.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

import numpy as np
import pandas as pd

from models import TokenInfo, Position, Signal, SignalType, RiskLevel


class Strategy(ABC):
    """
    Base strategy interface.

    Subclasses must implement:
      - evaluate_entry() → Optional[Signal]
      - evaluate_exit()  → Optional[Signal]

    Each strategy operates on a simple price/volume DataFrame with columns:
        timestamp, price, volume
    """

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @property
    @abstractmethod
    def risk_level(self) -> RiskLevel:
        ...

    @property
    def position_size_pct(self) -> float:
        """Fraction of available balance to allocate per trade (0.0–1.0)."""
        return 0.05  # default 5%

    @abstractmethod
    def evaluate_entry(
        self,
        token: TokenInfo,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        """
        Decide whether to open a position on this token.

        Args:
            token:       The token under evaluation.
            market_data: DataFrame with columns [timestamp, price, volume],
                         sorted ascending by timestamp.

        Returns:
            A BUY Signal if the strategy triggers, else None.
        """
        ...

    @abstractmethod
    def evaluate_exit(
        self,
        position: Position,
        market_data: pd.DataFrame,
    ) -> Optional[Signal]:
        """
        Decide whether to close an existing position.

        Args:
            position:    The currently open position.
            market_data: DataFrame with columns [timestamp, price, volume].

        Returns:
            A SELL Signal if the strategy triggers, else None.
        """
        ...

    # ──────────────────── Helpers ────────────────────

    @staticmethod
    def compute_ema(series: pd.Series, period: int) -> pd.Series:
        """Exponential Moving Average."""
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """Relative Strength Index."""
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
        avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        return 100 - (100 / (1 + rs))

    @staticmethod
    def compute_volume_ratio(volume: pd.Series, window: int = 20) -> pd.Series:
        """Ratio of current volume to rolling average volume."""
        avg = volume.rolling(window=window).mean()
        return volume / avg.replace(0, np.nan)

    @staticmethod
    def compute_macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
        """MACD (Moving Average Convergence Divergence)."""
        fast_ema = series.ewm(span=fast, adjust=False).mean()
        slow_ema = series.ewm(span=slow, adjust=False).mean()
        macd_line = fast_ema - slow_ema
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        histogram = macd_line - signal_line
        return pd.DataFrame({'macd': macd_line, 'signal': signal_line, 'hist': histogram})

    @staticmethod
    def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Average True Range (simplified version using close if high/low absent)."""
        # If High/Low aren't present (we only have close 'price' in generic market_data), we proxy it:
        if 'high' not in df.columns:
            return df['price'].rolling(window=period).std() * 0.5 # Basic volatility proxy
            
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['price'].shift())
        low_close = np.abs(df['low'] - df['price'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        true_range = np.max(ranges, axis=1)
        return true_range.rolling(window=period).mean()

    @staticmethod
    def compute_vwap(df: pd.DataFrame) -> pd.Series:
        """Volume Weighted Average Price (cumulative from df start)."""
        vp = df['price'] * df['volume']
        return vp.cumsum() / df['volume'].cumsum()
        
    @staticmethod
    def compute_acceleration(series: pd.Series, period: int = 3) -> pd.Series:
        """Price acceleration (change in momentum over period)."""
        velocity = series.diff(period)
        acceleration = velocity.diff(period)
        return acceleration
