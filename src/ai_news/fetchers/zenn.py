"""Zenn フェッチャー。

Zenn には公式の記事APIが無い。ただし Web が使っている JSON エンドポイント
(`/api/articles`) からは「いいね数」が取れて、スコアリングの精度が大きく上がる。
そこで JSON を第1候補にし、**壊れていたら自動で公式RSSに落とす**二段構えにしている。
RSS にはいいね数が無いので、その場合は新しさとキーワードだけで順位が決まる。
"""

from __future__ import annotations

import logging
from urllib.parse import quote

from ..config import Genre, Http, Source
from ..models import Article
from ..util import parse_datetime, strip_html
from ._http import get
from .rss import parse_feed_bytes

log = logging.getLogger(__name__)

ZENN_ORIGIN = "https://zenn.dev"
ZENN_API = f"{ZENN_ORIGIN}/api/articles"


def parse_zenn_json(payload: dict, source: Source, genre: Genre, max_items: int = 50) -> list[Article]:
    """Zenn の JSON レスポンスを Article に変換する（ネットワーク不要）。"""
    articles: list[Article] = []

    for item in (payload.get("articles") or [])[:max_items]:
        title = item.get("title") or ""
        path = item.get("path") or ""
        if not title or not path:
            continue

        user = item.get("user") or {}
        liked = item.get("liked_count")

        articles.append(
            Article(
                title=strip_html(title),
                url=f"{ZENN_ORIGIN}{path}" if path.startswith("/") else path,
                source_name=source.name,
                genre_id=genre.id,
                published_at=parse_datetime(item.get("published_at") or item.get("created_at")),
                summary="",  # Zenn の JSON には本文要約が含まれない
                author=user.get("name") or user.get("username") or "",
                engagement=int(liked) if isinstance(liked, (int, float)) else None,
                engagement_label=f"♥ {int(liked)}" if isinstance(liked, (int, float)) else "",
                source_weight=source.weight,
            )
        )

    return articles


def _fetch_json(source: Source, genre: Genre, http: Http) -> list[Article]:
    response = get(
        ZENN_API,
        http,
        headers={"Accept": "application/json"},
        params={"topicname": source.topic, "order": "latest"},
    )
    payload = response.json()
    if not isinstance(payload, dict) or "articles" not in payload:
        raise ValueError("Zenn JSON API のレスポンス形式が想定外です")
    return parse_zenn_json(payload, source, genre, http.max_items_per_source)


def _fetch_rss(source: Source, genre: Genre, http: Http) -> list[Article]:
    url = f"{ZENN_ORIGIN}/topics/{quote(source.topic, safe='')}/feed"
    response = get(url, http)
    return parse_feed_bytes(response.content, source, genre, http.max_items_per_source)


def fetch_zenn(source: Source, genre: Genre, http: Http) -> list[Article]:
    try:
        articles = _fetch_json(source, genre, http)
        if articles:
            return articles
        log.info("Zenn JSON が0件だったため RSS を試します: %s", source.name)
    except Exception as exc:
        log.warning(
            "Zenn JSON API 失敗のため RSS にフォールバックします: %s (%s: %s)",
            source.name,
            type(exc).__name__,
            exc,
        )

    return _fetch_rss(source, genre, http)
