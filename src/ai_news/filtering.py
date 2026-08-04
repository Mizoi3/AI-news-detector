"""記事の絞り込みとキーワード適合度の算出。

ニュース系フィードは一般ITニュースが大半なので、まずここで AI 関連だけに絞る。
Zenn/Qiita は元から AI トピックで集めているため絞り込みは行わず、
キーワードスコアだけを加点材料として使う（`require_keyword: false`）。
"""

from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import urlsplit

from .config import Config, Genre
from .models import Article
from .util import now_utc

# 「AI」のような短い英字キーワードが "CHAIR" や "said" の一部に誤マッチしないよう、
# 英数字のみのキーワードは単語境界付きで照合する。
_ASCII_ONLY = re.compile(r"^[A-Za-z0-9 .+#-]+$")


def _compile_keyword(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword)
    if _ASCII_ONLY.match(keyword):
        # 日本語には単語境界が無いので、英数字キーワードにだけ適用する
        return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def build_keyword_matchers(keywords: dict[str, float]) -> list[tuple[str, re.Pattern[str], float]]:
    """キーワード辞書を (表記, 正規表現, 重み) のリストに前処理する。"""
    return [(kw, _compile_keyword(kw), weight) for kw, weight in keywords.items()]


def keyword_score(
    article: Article,
    matchers: list[tuple[str, re.Pattern[str], float]],
    title_multiplier: float,
) -> tuple[float, list[str]]:
    """キーワード適合度（生の点数）とヒットしたキーワードを返す。

    タイトル中の一致は本文中より重く数える。同じキーワードが何度出てきても
    1回ぶんしか数えない（連呼で不当に順位が上がるのを防ぐ）。
    """
    title = article.title or ""
    body = article.summary or ""

    total = 0.0
    hits: list[str] = []

    for label, pattern, weight in matchers:
        in_title = bool(pattern.search(title))
        in_body = bool(pattern.search(body))
        if not (in_title or in_body):
            continue

        total += weight * (title_multiplier if in_title else 1.0)
        hits.append(label)

    return total, hits


def is_excluded(article: Article, config: Config) -> bool:
    """広告記事や除外ドメインを弾く。"""
    title = article.title or ""
    if any(word and word in title for word in config.exclude.title_contains):
        return True

    if config.exclude.domains:
        host = urlsplit(article.url).netloc.lower()
        host = host[4:] if host.startswith("www.") else host
        if any(domain.lower() in host for domain in config.exclude.domains):
            return True

    return False


def within_window(article: Article, genre: Genre) -> bool:
    """収集ウィンドウ内の記事か。

    日時が取れなかった記事は捨てずに残す（古い可能性はあるが、
    新しさスコアが最低値になるので上位に来にくい）。
    """
    if article.published_at is None:
        return True
    cutoff = now_utc() - timedelta(hours=genre.window_hours)
    # 未来日時（フィード側の設定ミス）も許容する
    return article.published_at >= cutoff


def filter_articles(articles: list[Article], config: Config) -> list[Article]:
    """除外ルール・ウィンドウ・キーワード必須ジャンルの絞り込みをまとめて適用する。

    副作用として各記事に keyword_raw / keyword_hits を書き込む
    （後段の scoring がそのまま使う）。
    """
    matchers = build_keyword_matchers(config.keywords)
    multiplier = config.scoring.title_match_multiplier
    genres = {g.id: g for g in config.genres}
    kept: list[Article] = []

    for article in articles:
        genre = genres.get(article.genre_id)
        if genre is None:
            continue
        if is_excluded(article, config):
            continue
        if not within_window(article, genre):
            continue

        raw, hits = keyword_score(article, matchers, multiplier)
        article.keyword_raw = raw
        article.keyword_hits = hits

        if genre.require_keyword and raw <= 0:
            continue

        kept.append(article)

    return kept
