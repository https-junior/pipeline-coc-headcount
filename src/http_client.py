"""Cliente HTTP resiliente com timeout padrão e retry/backoff exponencial."""

from __future__ import annotations

from typing import AbstractSet, Mapping

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

RETRY_STATUS_FORCELIST: tuple[int, ...] = (429, 500, 502, 503, 504)
DEFAULT_ALLOWED_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS"})


class TimeoutHTTPAdapter(HTTPAdapter):
    """HTTPAdapter que aplica timeout padrão sempre que não informado na chamada."""

    def __init__(self, timeout: float | tuple[float, float] = 15.0, *args, **kwargs) -> None:
        self.timeout = timeout
        super().__init__(*args, **kwargs)

    def send(self, request, **kwargs):
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = self.timeout
        return super().send(request, **kwargs)


def build_http_session(
    timeout: float | tuple[float, float] = 15.0,
    max_retries: int = 5,
    backoff_factor: float = 2.0,
    allowed_methods: AbstractSet[str] = DEFAULT_ALLOWED_METHODS,
    headers: Mapping[str, str] | None = None,
) -> requests.Session:
    """Cria uma requests.Session com Retry exponencial e timeout obrigatório."""
    retry = Retry(
        total=max_retries,
        connect=max_retries,
        read=max_retries,
        status=max_retries,
        backoff_factor=backoff_factor,
        status_forcelist=RETRY_STATUS_FORCELIST,
        allowed_methods=allowed_methods,
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = TimeoutHTTPAdapter(
        timeout=timeout,
        max_retries=retry,
        pool_connections=10,
        pool_maxsize=10,
    )
    session = requests.Session()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    if headers:
        session.headers.update(headers)
    return session
