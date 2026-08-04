"""情報源ごとのフェッチャー。

すべて `fetch(source, genre, http, ...) -> list[Article]` の形に揃えてあり、
1つのソースが落ちても他を止めないよう `fetch_source` が例外を吸収する。
"""

from __future__ import annotations

import logging

from ..config import Genre, Http, Source
from ..models import Article
from .qiita import fetch_qiita
from .rss import fetch_rss
from .zenn import fetch_zenn

log = logging.getLogger(__name__)

_FETCHERS = {
    "rss": fetch_rss,
    "zenn": fetch_zenn,
    "qiita": fetch_qiita,
}


def fetch_source(source: Source, genre: Genre, http: Http) -> list[Article]:
    """1ソースを取得する。失敗しても例外を投げず空リストを返す。"""
    fetcher = _FETCHERS.get(source.type)
    if fetcher is None:
        log.warning("未知のソース種別 '%s' をスキップします (%s)", source.type, source.name)
        return []

    try:
        articles = fetcher(source, genre, http)
    except Exception as exc:  # ネットワーク断・仕様変更でも全体を止めない
        log.warning("取得失敗: %s (%s: %s)", source.name, type(exc).__name__, exc)
        return []

    log.info("取得: %s -> %d件", source.name, len(articles))
    return articles


def fetch_all(genres: list[Genre], http: Http) -> list[Article]:
    """全ジャンル・全ソースを取得して1本のリストにまとめる。"""
    articles: list[Article] = []
    for genre in genres:
        for source in genre.sources:
            articles.extend(fetch_source(source, genre, http))
    return articles


__all__ = ["fetch_all", "fetch_source", "fetch_rss", "fetch_zenn", "fetch_qiita"]
