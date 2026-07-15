"""Pydantic request models for the API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Position(BaseModel):
    ticker: str
    cost: float | None = None
    shares: float | None = None
    budget: float | None = None  # cash to deploy for a no-position entry
    price: float | None = None  # manual current-price override (else yfinance)


class AnalyzeRequest(BaseModel):
    positions: list[Position]
    date: str  # ISO YYYY-MM-DD
    provider: str | None = None
    deep_model: str | None = None
    quick_model: str | None = None
    backend_url: str | None = None
    fast: bool = True
    debate_rounds: int = 1
    risk_rounds: int = 1
    language: str = "English"  # "English" | "简体中文"
    validate_tickers: bool = True


class ValidateRequest(BaseModel):
    tickers: list[str] = Field(default_factory=list)


class ByRunRequest(BaseModel):
    run: str  # report directory name, e.g. NVDA_20260709_181500
    cost: float | None = None
    shares: float | None = None
    budget: float | None = None
