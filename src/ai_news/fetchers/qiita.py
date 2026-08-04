"""Qiita フェッチャー（公式 API v2）。

LGTM 数とストック数が取れるので、スコアリングのエンゲージメント項がそのまま使える。

レート制限:
  - 未認証: 60 req/h
  - QIITA_TOKEN あり: 1000 req/h
1日1回・タグ数ぶんのリクエストしか投げないので未認証でも足りるが、
トークンがあれば自動で使う。
"""

from __future__ import annotations

import os
from datetime import timedelta

from ..config import Genre, Http, Source
from ..models import Article
from ..util import now_utc, parse_datetime, strip_html, truncate
from ._http import get

QIITA_API = "https://qiita.com/api/v2/items"


def parse_qiita_items(items: list[dict], source: Source, genre: Genre, max_items: int = 50) -> list[Article]:
    """Qiita API のレスポンスを Article に変換する（ネットワーク不要）。"""
    articles: list[Article] = []

    for item in items[:max_items]:
        title = item.get("title") or ""
        url = item.get("url") or ""
        if not title or not url:
            continue

        likes = int(item.get("likes_count") or 0)
        stocks = int(item.get("stocks_count") or 0)
        user = item.get("user") or {}

        articles.append(
            Article(
                title=strip_html(title),
                url=url,
                source_name=source.name,
                genre_id=genre.id,
                published_at=parse_datetime(item.get("created_at")),
                summary=truncate(strip_html(item.get("body") or ""), 160),
                author=user.get("id") or "",
                # LGTM とストックの合計を人気度とみなす
                engagement=likes + stocks,
                engagement_label=f"LGTM {likes} · ストック {stocks}",
                source_weight=source.weight,
            )
        )

    return articles


def fetch_qiita(source: Source, genre: Genre, http: Http) -> list[Article]:
    # 期間指定はサーバー側で絞るための最適化。仮に無視されても
    # 後段の window フィルタで同じ結果になるので安全側に倒せる。
    since = (now_utc() - timedelta(hours=genre.window_hours)).date().isoformat()
    query = f"tag:{source.tag} created:>={since}"

    headers = {"Accept": "application/json"}
    token = os.environ.get("QIITA_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = get(
        QIITA_API,
        http,
        headers=headers,
        params={"query": query, "per_page": min(http.max_items_per_source, 100), "page": 1},
    )
    items = response.json()
    if not isinstance(items, list):
        raise ValueError("Qiita API のレスポンス形式が想定外です")

    return parse_qiita_items(items, source, genre, http.max_items_per_source)
