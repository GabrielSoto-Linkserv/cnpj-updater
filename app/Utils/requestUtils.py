"""Backward-compatible re-export of the rate-limited HTTP session helpers."""

from .http import RateLimitedSession, criar_sessao_com_retry_e_backoff

__all__ = ["RateLimitedSession", "criar_sessao_com_retry_e_backoff"]
