"""
Security & Reliability Checker — Anti-Rug / Anti-Scam auditor.
Integrates with GoPlusLabs API to audit smart contracts and score risk.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import httpx
from loguru import logger

from config import settings
from models import TokenInfo, SecurityReport


class SecurityChecker:
    """
    Audits token contracts via GoPlusLabs API and computes a composite risk score.

    Risk scoring (0–100):
        0–20   → Very safe
        21–40  → Acceptable risk
        41–60  → Elevated risk — caution
        61–80  → High risk — likely scam
        81–100 → Extreme risk — almost certainly a rug
    """

    CHAIN_MAP = {
        "solana": "solana",
        "ethereum": "1",
        "bsc": "56",
        "polygon": "137",
        "arbitrum": "42161",
        "base": "8453",
    }

    def __init__(self) -> None:
        self.base_url = settings.GOPLUS_BASE_URL
        self._client: Optional[httpx.AsyncClient] = None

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

    # ──────────────────── Main Audit ────────────────────

    async def audit(self, token: TokenInfo) -> SecurityReport:
        """
        Run a full security audit on a token. Returns a SecurityReport
        with a composite risk_score (0 = safe, 100 = scam).
        """
        report = SecurityReport(
            token_address=token.address,
            token_name=token.name,
        )

        chain_id = self.CHAIN_MAP.get(token.chain.lower())
        if not chain_id:
            # Unknown chain — run only custom checks, low base score
            report.flags.append(f"Unknown chain: {token.chain} — no API audit")
            report = self._apply_custom_checks(token, report)
            report.risk_score = self._compute_risk_score(report)
            return report

        client = await self._get_client()

        try:
            url = f"{self.base_url}/api/v1/token_security/{chain_id}"
            resp = await client.get(url, params={"contract_addresses": token.address})
            resp.raise_for_status()
            data = resp.json()

            result = data.get("result")
            token_data = None
            if result:
                token_data = result.get(token.address.lower()) or result.get(token.address, {})

            if token_data:
                report = self._parse_goplus_response(token, token_data)
            else:
                # No API data — apply only our custom checks with a LOW base score
                report.flags.append("No GoPlus data — relying on custom checks only")
                report = self._apply_custom_checks(token, report)
                report.risk_score = self._compute_risk_score(report)

        except httpx.HTTPError as exc:
            logger.warning(f"[Security] GoPlusLabs API error for {token.symbol}: {exc}")
            report.flags.append(f"API error — custom checks only: {exc}")
            report = self._apply_custom_checks(token, report)
            report.risk_score = self._compute_risk_score(report)

        logger.info(
            f"[Security] {token.symbol} → risk_score={report.risk_score}, "
            f"passed={report.passed}, flags={report.flags}"
        )
        return report

    # ──────────────────── Parsing & Scoring ────────────────────

    def _parse_goplus_response(self, token: TokenInfo, data: dict) -> SecurityReport:
        """Parse the GoPlusLabs response dict and compute risk score."""

        def _bool(val) -> bool:
            """GoPlusLabs returns '1'/'0' strings."""
            return str(val) == "1"

        def _float(val, default: float = 0.0) -> float:
            try:
                return float(val)
            except (TypeError, ValueError):
                return default

        report = SecurityReport(
            token_address=token.address,
            token_name=token.name,
            is_honeypot=_bool(data.get("is_honeypot", "0")),
            has_mint_authority=_bool(data.get("is_mintable", "0")),
            is_open_source=_bool(data.get("is_open_source", "1")),
            owner_can_change_balance=_bool(data.get("owner_change_balance", "0")),
            buy_tax_pct=_float(data.get("buy_tax", 0)) * 100,
            sell_tax_pct=_float(data.get("sell_tax", 0)) * 100,
        )

        # ── Liquidity lock analysis ──
        lp_holders = data.get("lp_holders", [])
        locked_pct = 0.0
        if isinstance(lp_holders, list):
            for holder in lp_holders:
                if _bool(holder.get("is_locked", "0")):
                    locked_pct += _float(holder.get("percent", 0)) * 100
        report.is_liquidity_locked = locked_pct > 50
        report.liquidity_lock_pct = locked_pct

        # ── Top holder concentration ──
        holders = data.get("holders", [])
        if isinstance(holders, list):
            top_10_pct = sum(_float(h.get("percent", 0)) for h in holders[:10]) * 100
            report.top_holder_pct = top_10_pct

        # ── V2 Custom Checks ──
        report = self._apply_custom_checks(token, report)

        # ── Composite risk score ──
        report.risk_score = self._compute_risk_score(report)
        report.audited_at = datetime.now(timezone.utc)

        return report

    def _apply_custom_checks(self, token: TokenInfo, report: SecurityReport) -> SecurityReport:
        """Apply V2 custom risk checks that don't require API data."""
        age_delta = datetime.now(timezone.utc) - token.created_at
        report.age_hours = age_delta.total_seconds() / 3600.0

        if token.market_cap > 0:
            report.liquidity_to_mcap_ratio = token.liquidity_usd / token.market_cap
        else:
            report.liquidity_to_mcap_ratio = 0.0
            
        return report

    def _compute_risk_score(self, report: SecurityReport) -> int:
        """
        Weighted risk scoring system.
        Each red flag adds to the score; capped at 100.
        """
        score = 0
        flags: list[str] = []

        # Critical flags (high weight)
        if report.is_honeypot:
            score += 40
            flags.append("HONEYPOT detected — cannot sell")

        if report.has_mint_authority:
            score += 20
            flags.append("Mint authority is active — supply can be inflated")

        if report.owner_can_change_balance:
            score += 25
            flags.append("Owner can change balances")

        # Tax flags
        if report.buy_tax_pct > 10:
            score += 10
            flags.append(f"High buy tax: {report.buy_tax_pct:.1f}%")

        if report.sell_tax_pct > 10:
            score += 15
            flags.append(f"High sell tax: {report.sell_tax_pct:.1f}%")

        # Liquidity flags
        if not report.is_liquidity_locked:
            score += 15
            flags.append("Liquidity is NOT locked")

        # Holder concentration
        if report.top_holder_pct > 50:
            score += 15
            flags.append(f"Top 10 holders own {report.top_holder_pct:.1f}% of supply")
        elif report.top_holder_pct > 30:
            score += 8
            flags.append(f"Top 10 holders own {report.top_holder_pct:.1f}% of supply")

        # Closed source
        if not report.is_open_source:
            score += 10
            flags.append("Contract is not open-source / not verified")

        # ── V2 Custom Risk Penalties ──
        # 1. Very young tokens are highly risky
        if report.age_hours < 1.0:
            score += 15
            flags.append(f"Token is very new: {report.age_hours:.1f} hours old")
            report.is_custom_risk_passed = False
            
        # 2. Liquidity / MCap Ratio anomalies
        # Healthy ratio is typically 5% to 30%
        if report.liquidity_to_mcap_ratio < 0.02 and report.liquidity_to_mcap_ratio > 0:
            score += 20
            flags.append(f"Extremely low liquidity ratio: {report.liquidity_to_mcap_ratio*100:.1f}%")
            report.is_custom_risk_passed = False
        elif report.liquidity_to_mcap_ratio > 0.8:
            score += 15
            flags.append(f"Suspiciously high liquidity ratio: {report.liquidity_to_mcap_ratio*100:.1f}%")
            report.is_custom_risk_passed = False

        report.flags = flags
        return min(score, 100)

    # ──────────────────── Convenience ────────────────────

    def is_safe(self, report: SecurityReport, max_risk: int = 50) -> bool:
        """Quick check: is the token below the given risk threshold?"""
        return report.risk_score <= max_risk

    async def audit_and_check(
        self, token: TokenInfo, max_risk: int = 50
    ) -> tuple[SecurityReport, bool]:
        """Audit a token and return (report, is_safe) in one call."""
        report = await self.audit(token)
        return report, self.is_safe(report, max_risk)
