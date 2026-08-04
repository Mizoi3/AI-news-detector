"""重複排除・送信済み除外・ジャンル枠選定の検証。"""

from __future__ import annotations

from ai_news.selector import dedupe, exclude_sent, select
from ai_news.util import normalize_url
from conftest import make_article


# --- URL正規化と重複排除 ------------------------------------------------------


def test_normalize_url_strips_tracking_params():
    assert normalize_url("https://example.com/a?utm_source=rss&utm_medium=feed") == "https://example.com/a"
    assert normalize_url("https://example.com/a?id=3&utm_source=x") == "https://example.com/a?id=3"


def test_normalize_url_unifies_host_and_trailing_slash():
    assert normalize_url("http://www.Example.com/a/") == normalize_url("https://example.com/a")


def test_normalize_url_drops_fragment():
    assert normalize_url("https://example.com/a#section") == "https://example.com/a"


def test_dedupe_merges_same_article_from_multiple_topics():
    """同じ記事が Zenn の複数トピックに載っていても1本にまとめる。"""
    a = make_article("同じ記事", url="https://zenn.dev/u/articles/x", engagement=None, source_name="Zenn / AI")
    b = make_article("同じ記事", url="https://zenn.dev/u/articles/x?utm_source=feed", engagement=50, source_name="Zenn / LLM")

    result = dedupe([a, b])

    assert len(result) == 1
    # いいね数が取れているほうを残す
    assert result[0].engagement == 50


def test_dedupe_keeps_distinct_articles():
    a = make_article("記事A", url="https://example.com/a")
    b = make_article("記事B", url="https://example.com/b")
    assert len(dedupe([a, b])) == 2


# --- 送信済み除外 -------------------------------------------------------------


def test_exclude_sent_removes_previously_delivered():
    fresh = make_article("新しい記事", url="https://example.com/new")
    already = make_article("送信済み記事", url="https://example.com/old?utm_source=x")
    articles = dedupe([fresh, already])

    remaining = exclude_sent(articles, {"https://example.com/old"})

    assert [a.title for a in remaining] == ["新しい記事"]


# --- ジャンル枠での選定 --------------------------------------------------------


def _fill(genre_id: str, count: int, base_score: float = 0.5):
    articles = []
    for i in range(count):
        article = make_article(f"{genre_id}-{i}", url=f"https://example.com/{genre_id}/{i}", genre_id=genre_id)
        article.score = base_score - i * 0.01
        article.canonical_url = article.url
        articles.append(article)
    return articles


def test_selects_configured_quota_per_genre(config):
    articles = _fill("zenn", 10) + _fill("qiita", 10) + _fill("news", 10)
    selection = select(articles, config)

    counts = {genre.id: len(items) for genre, items in selection.groups}
    assert counts == {"zenn": 3, "qiita": 3, "news": 4}
    assert selection.count == 10
    assert selection.backfilled == 0


def test_picks_highest_scoring_within_genre(config):
    articles = _fill("zenn", 10) + _fill("qiita", 10) + _fill("news", 10)
    selection = select(articles, config)

    for _genre, items in selection.groups:
        scores = [a.score for a in items]
        assert scores == sorted(scores, reverse=True)
    # zenn-0 が最高スコアなので必ず選ばれる
    assert "zenn-0" in [a.title for a in selection.articles]


def test_backfills_from_other_genres_to_reach_total(config):
    """ニュースが枯れても合計10本を維持する。"""
    articles = _fill("zenn", 10) + _fill("qiita", 10) + _fill("news", 2)
    selection = select(articles, config)

    counts = {genre.id: len(items) for genre, items in selection.groups}
    assert counts["news"] == 2
    assert selection.count == 10
    assert selection.backfilled == 2
    # 繰り上げは Zenn/Qiita のどちらかから
    assert counts["zenn"] + counts["qiita"] == 8


def test_reports_shortfall_when_total_unreachable(config):
    """全体で10本に届かないときは、届いたぶんだけ返す。"""
    articles = _fill("zenn", 2) + _fill("qiita", 1) + _fill("news", 1)
    selection = select(articles, config)

    assert selection.count == 4
    assert selection.backfilled == 0


def test_empty_genres_are_omitted_from_groups(config):
    articles = _fill("zenn", 3)
    selection = select(articles, config)

    assert [genre.id for genre, _ in selection.groups] == ["zenn"]
    assert selection.count == 3
