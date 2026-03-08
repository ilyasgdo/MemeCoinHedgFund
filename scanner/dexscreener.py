"""
DexScreener-based scanner for new token pairs and volume spikes.
Uses the free DexScreener API (no key required).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

import httpx
from loguru import logger

from config import settings
from models import TokenInfo


class DexScreenerScanner:
    """Polls DexScreener for new pairs and trending tokens."""

    def __init__(self) -> None:
        self.base_url = settings.DEXSCREENER_BASE_URL
        self._client: Optional[httpx.AsyncClient] = None
        self._seen_pairs: set[str] = set()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(15.0),
                headers={"Accept": "application/json"},
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ──────────────────── New Pairs ────────────────────

    async def scan_new_pairs(self) -> list[TokenInfo]:
        """Fetch the latest token profiles from DexScreener across tracked chains."""
        client = await self._get_client()
        tokens: list[TokenInfo] = []

        try:
            resp = await client.get(f"{self.base_url}/token-profiles/latest/v1")
            resp.raise_for_status()
            data = resp.json()

            for item in data if isinstance(data, list) else []:
                chain = item.get("chainId", "")
                
                # V2: Filter by targeted chains if we want, or just accept the feed
                if chain not in ["solana", "ethereum", "base", "bsc"]:
                    continue
                    
                address = item.get("tokenAddress", "")
                pair_key = f"{chain}:{address}"

                if pair_key in self._seen_pairs:
                    continue
                self._seen_pairs.add(pair_key)

                token = TokenInfo(
                    address=address,
                    name=item.get("description", "Unknown")[:60],
                    symbol=item.get("tokenAddress", "")[:8],
                    chain=chain,
                    created_at=datetime.now(timezone.utc),
                )
                tokens.append(token)

            logger.info(f"[Scanner] Found {len(tokens)} new token profiles")

        except httpx.HTTPError as exc:
            logger.warning(f"[Scanner] DexScreener token-profiles error: {exc}")

        return tokens

    # ──────────────────── Volume Spikes / Boosted ────────────────────

    async def scan_boosted_tokens(self) -> list[TokenInfo]:
        """Fetch the latest boosted (trending) tokens from DexScreener."""

        client = await self._get_client()
        tokens: list[TokenInfo] = []

        try:
            resp = await client.get(f"{self.base_url}/token-boosts/latest/v1")
            resp.raise_for_status()
            data = resp.json()

            for item in data if isinstance(data, list) else []:
                chain = item.get("chainId", "")
                address = item.get("tokenAddress", "")

                token = TokenInfo(
                    address=address,
                    name=item.get("description", "Boosted")[:60],
                    symbol=address[:8],
                    chain=chain,
                    created_at=datetime.now(timezone.utc),
                )
                tokens.append(token)

            logger.info(f"[Scanner] Found {len(tokens)} boosted tokens")

        except httpx.HTTPError as exc:
            logger.warning(f"[Scanner] DexScreener boosts error: {exc}")

        return tokens

    # ──────────────────── Pair Detail ────────────────────

    async def get_pair_data(self, chain: str, pair_address: str) -> Optional[TokenInfo]:
        """Fetch detailed pair data for a specific pair address."""
        client = await self._get_client()

        try:
            resp = await client.get(f"{self.base_url}/latest/dex/pairs/{chain}/{pair_address}")
            resp.raise_for_status()
            data = resp.json()

            pairs = data.get("pairs", [])
            if not pairs:
                return None

            p = pairs[0]
            base = p.get("baseToken", {})

            return TokenInfo(
                address=base.get("address", ""),
                name=base.get("name", "Unknown"),
                symbol=base.get("symbol", "???"),
                chain=p.get("chainId", chain),
                liquidity_usd=p.get("liquidity", {}).get("usd", 0),
                volume_24h=p.get("volume", {}).get("h24", 0),
                price_usd=float(p.get("priceUsd", 0)),
                price_change_5m=p.get("priceChange", {}).get("m5", 0),
                price_change_1h=p.get("priceChange", {}).get("h1", 0),
                market_cap=p.get("marketCap", 0) or 0,
                pair_address=p.get("pairAddress", pair_address),
                dex=p.get("dexId", ""),
            )

        except httpx.HTTPError as exc:
            logger.warning(f"[Scanner] DexScreener pair lookup error: {exc}")
            return None

    # ──────────────────── Search by Token Address ────────────────────

    async def search_token(self, query: str) -> list[TokenInfo]:
        """Search DexScreener for tokens matching a query string."""
        client = await self._get_client()
        tokens: list[TokenInfo] = []

        try:
            resp = await client.get(
                f"{self.base_url}/latest/dex/search",
                params={"q": query},
            )
            resp.raise_for_status()
            data = resp.json()

            for p in data.get("pairs", [])[:10]:
                base = p.get("baseToken", {})
                tokens.append(TokenInfo(
                    address=base.get("address", ""),
                    name=base.get("name", "Unknown"),
                    symbol=base.get("symbol", "???"),
                    chain=p.get("chainId", ""),
                    liquidity_usd=p.get("liquidity", {}).get("usd", 0),
                    volume_24h=p.get("volume", {}).get("h24", 0),
                    price_usd=float(p.get("priceUsd", 0) or 0),
                    price_change_5m=p.get("priceChange", {}).get("m5", 0),
                    price_change_1h=p.get("priceChange", {}).get("h1", 0),
                    market_cap=p.get("marketCap", 0) or 0,
                    pair_address=p.get("pairAddress", ""),
                    dex=p.get("dexId", ""),
                ))

        except httpx.HTTPError as exc:
            logger.warning(f"[Scanner] DexScreener search error: {exc}")

        return tokens
