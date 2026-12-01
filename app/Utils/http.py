"""Rate-limited requests session with urllib3 retry/backoff."""

from __future__ import annotations

import time
from typing import Any

import requests as r
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class RateLimitedSession(r.Session):
    """Session that spaces requests and backs off on 429/422."""

    def __init__(
        self,
        delay: float = 1.0,
        backoff_factor: float = 2.0,
        max_delay: float = 60.0,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.base_delay = delay
        self.delay = delay
        self.backoff_factor = backoff_factor
        self.max_delay = max_delay
        self.last_request_time: float | None = None

    def request(self, *args: Any, **kwargs: Any) -> r.Response:
        if self.last_request_time is not None:
            elapsed = time.time() - self.last_request_time
            if elapsed < self.delay:
                time.sleep(self.delay - elapsed)

        self.last_request_time = time.time()

        try:
            response = super().request(*args, **kwargs)
            if response.status_code in (429, 422):
                print(
                    f"[AVISO] Código {response.status_code} recebido. "
                    "Aumentando o delay."
                )
                self.delay = min(self.delay * self.backoff_factor, self.max_delay)
            else:
                self.delay = self.base_delay
            return response
        except r.RequestException as exc:
            print(f"[ERRO] Requisição falhou: {exc}")
            raise


def criar_sessao_com_retry_e_backoff(
    delay: float = 1.5,
    total: int = 5,
    backoff_factor: float = 1.0,
) -> RateLimitedSession:
    """Build a RateLimitedSession with HTTPAdapter retries for 5xx."""
    session = RateLimitedSession(delay=delay)
    retry = Retry(
        total=total,
        backoff_factor=backoff_factor,
        raise_on_status=False,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
        connect=5,
        read=5,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session
