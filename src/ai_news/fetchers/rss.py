"""汎用 RSS 2.0 / Atom / RDF(RSS 1.0) フェッチャー。

Yahoo!ニュース(RSS2.0)・日経クロステック(RDF)・Publickey(Atom) を同じコードで扱う。
feedparser がフォーマットの差を吸収してくれるので、こちらは正規化に専念する。
"""

from __future__ import annotations

import feedparser

from ..config import Genre, Http, Source
from ..models import Article
from ..util import parse_datetime, strip_html, truncate
from ._http import get


def parse_feed_bytes(content: bytes, source: Source, genre: Genre, max_items: int = 50) -> list[Article]:
    """フィードのバイト列を Article のリストに変換する（ネットワーク不要）。"""
    feed = feedparser.parse(content)
    articles: list[Article] = []

    for entry in feed.entries[:max_items]:
        link = entry.get("link") or ""
        title = entry.get("title") or ""
        if not link or not title:
            continue

        # 発行日時のキーはフォーマットによって違う。ありそうな順に見る。
        published = None
        for key in ("published", "updated", "created", "dc_date", "date"):
            published = parse_datetime(entry.get(key))
            if published:
                break

        summary = strip_html(entry.get("summary") or entry.get("description") or "")

        articles.append(
            Article(
                title=strip_html(title),
                url=link,
                source_name=source.name,
                genre_id=genre.id,
                published_at=published,
                summary=truncate(summary, 160),
                author=entry.get("author", "") or "",
                engagement=None,
                source_weight=source.weight,
            )
        )

    return articles


def fetch_rss(source: Source, genre: Genre, http: Http) -> list[Article]:
    response = get(source.url, http)
    return parse_feed_bytes(response.content, source, genre, http.max_items_per_source)
