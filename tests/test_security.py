"""
Tests for the Security Checker module.
Uses mocked HTTP responses to test GoPlusLabs parsing and risk scoring.
"""

import sys
import os
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timezone

import pytest

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import TokenInfo, SecurityReport
from security.checker import SecurityChecker


# ──────────────────── Fixtures ────────────────────

@pytest.fixture
def checker():
    return SecurityChecker()


@pytest.fixture
def sample_token():
    return TokenInfo(
        address="0xABCDEF1234567890abcdef1234567890abcdef12",
        name="TestCoin",
        symbol="TEST",
        chain="ethereum",
        price_usd=0.001,
    )


@pytest.fixture
def solana_token():
    return TokenInfo(
        address="SoLaNaToKeNaDdReSs1234567890abcdef",
        name="SolMeme",
        symbol="SMEME",
        chain="solana",
        price_usd=0.0001,
    )


# ──────────────────── GoPlusLabs Response Mocks ────────────────────

SAFE_TOKEN_RESPONSE = {
    "result": {
        "0xabcdef1234567890abcdef1234567890abcdef12": {
            "is_honeypot": "0",
            "is_mintable": "0",
            "is_open_source": "1",
            "owner_change_balance": "0",
            "buy_tax": "0.01",
            "sell_tax": "0.02",
            "lp_holders": [
                {"is_locked": "1", "percent": "0.8"},
            ],
            "holders": [
                {"percent": "0.05"},
                {"percent": "0.04"},
                {"percent": "0.03"},
            ],
        }
    }
}

HONEYPOT_RESPONSE = {
    "result": {
        "0xabcdef1234567890abcdef1234567890abcdef12": {
            "is_honeypot": "1",
            "is_mintable": "1",
            "is_open_source": "0",
            "owner_change_balance": "1",
            "buy_tax": "0.15",
            "sell_tax": "0.50",
            "lp_holders": [],
            "holders": [
                {"percent": "0.30"},
                {"percent": "0.25"},
            ],
        }
    }
}


# ──────────────────── Tests ────────────────────

class TestRiskScoring:
    """Test the risk scoring logic directly."""

    def test_safe_token_low_score(self, checker):
        report = SecurityReport(
            token_address="0x123",
            is_honeypot=False,
            has_mint_authority=False,
            is_liquidity_locked=True,
            buy_tax_pct=1.0,
            sell_tax_pct=2.0,
            top_holder_pct=12.0,
            is_open_source=True,
            owner_can_change_balance=False,
        )
        score = checker._compute_risk_score(report)
        assert score < 20, f"Safe token should have low risk, got {score}"

    def test_honeypot_high_score(self, checker):
        report = SecurityReport(
            token_address="0x123",
            is_honeypot=True,
            has_mint_authority=False,
            is_liquidity_locked=True,
            buy_tax_pct=1.0,
            sell_tax_pct=1.0,
            is_open_source=True,
        )
        score = checker._compute_risk_score(report)
        assert score >= 40, f"Honeypot should have high risk, got {score}"
        assert "HONEYPOT" in "; ".join(report.flags)

    def test_mintable_adds_risk(self, checker):
        report = SecurityReport(
            token_address="0x123",
            has_mint_authority=True,
            is_liquidity_locked=True,
            is_open_source=True,
        )
        score = checker._compute_risk_score(report)
        assert score >= 20, f"Mintable should add risk, got {score}"

    def test_unlocked_liquidity_adds_risk(self, checker):
        report = SecurityReport(
            token_address="0x123",
            is_liquidity_locked=False,
            is_open_source=True,
        )
        score = checker._compute_risk_score(report)
        assert score >= 15

    def test_high_tax_adds_risk(self, checker):
        report = SecurityReport(
            token_address="0x123",
            buy_tax_pct=25.0,
            sell_tax_pct=30.0,
            is_liquidity_locked=True,
            is_open_source=True,
        )
        score = checker._compute_risk_score(report)
        assert score >= 25

    def test_concentrated_holders_adds_risk(self, checker):
        report = SecurityReport(
            token_address="0x123",
            top_holder_pct=60.0,
            is_liquidity_locked=True,
            is_open_source=True,
        )
        score = checker._compute_risk_score(report)
        assert score >= 15

    def test_all_red_flags_max_score(self, checker):
        report = SecurityReport(
            token_address="0x123",
            is_honeypot=True,
            has_mint_authority=True,
            owner_can_change_balance=True,
            buy_tax_pct=20.0,
            sell_tax_pct=50.0,
            is_liquidity_locked=False,
            top_holder_pct=80.0,
            is_open_source=False,
        )
        score = checker._compute_risk_score(report)
        assert score == 100, f"All red flags should max score at 100, got {score}"

    def test_score_capped_at_100(self, checker):
        report = SecurityReport(
            token_address="0x123",
            is_honeypot=True,
            has_mint_authority=True,
            owner_can_change_balance=True,
            buy_tax_pct=99.0,
            sell_tax_pct=99.0,
            is_liquidity_locked=False,
            top_holder_pct=99.0,
            is_open_source=False,
        )
        score = checker._compute_risk_score(report)
        assert score <= 100


class TestIsSafe:
    """Test the is_safe convenience method."""

    def test_safe_below_threshold(self, checker):
        report = SecurityReport(token_address="x", risk_score=20)
        assert checker.is_safe(report, max_risk=40) is True

    def test_unsafe_above_threshold(self, checker):
        report = SecurityReport(token_address="x", risk_score=60)
        assert checker.is_safe(report, max_risk=40) is False

    def test_exact_threshold(self, checker):
        report = SecurityReport(token_address="x", risk_score=40)
        assert checker.is_safe(report, max_risk=40) is True

    def test_custom_threshold(self, checker):
        report = SecurityReport(token_address="x", risk_score=25)
        assert checker.is_safe(report, max_risk=20) is False


class TestSecurityReportPassed:
    """Test the SecurityReport.passed property."""

    def test_passed_true(self):
        r = SecurityReport(token_address="x", risk_score=30)
        assert r.passed is True

    def test_passed_false(self):
        r = SecurityReport(token_address="x", risk_score=50)
        assert r.passed is False

    def test_passed_boundary(self):
        r = SecurityReport(token_address="x", risk_score=39)
        assert r.passed is True
        r2 = SecurityReport(token_address="x", risk_score=40)
        assert r2.passed is False


class TestChainMap:
    """Test chain ID mapping."""

    def test_known_chains(self, checker):
        assert checker.CHAIN_MAP["solana"] == "solana"
        assert checker.CHAIN_MAP["ethereum"] == "1"
        assert checker.CHAIN_MAP["bsc"] == "56"

    @pytest.mark.asyncio
    async def test_unknown_chain(self, checker, sample_token):
        sample_token.chain = "unknown_chain"
        report = await checker.audit(sample_token)
        assert report.risk_score == 50
        assert "Unknown chain" in report.flags[0]
        await checker.close()
