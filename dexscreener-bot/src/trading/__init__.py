"""
Trading module for DexScreener Bot
Supports multiple exchanges: GMGN, Binance
"""

from .binance_client import BinanceClient, BinanceTradingManager

__all__ = [
    "BinanceClient",
    "BinanceTradingManager",
]

