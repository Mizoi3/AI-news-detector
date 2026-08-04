"""HTTP 取得の共通処理。"""

from __future__ import annotations

import requests

from ..config import Http


def get(url: str, http: Http, *, headers: dict[str, str] | None = None, params: dict | None = None) -> requests.Response:
    """GET してステータスを検証したレスポンスを返す。"""
    merged = {
        "User-Agent": http.user_agent,
        "Accept-Language": "ja,en;q=0.8",
    }
    if headers:
        merged.update(headers)

    response = requests.get(url, headers=merged, params=params, timeout=http.timeout_seconds)
    response.raise_for_status()
    return response
