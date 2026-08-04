"""絞り込みとスコアリングの検証。"""

from __future__ import annotations

from ai_news.filtering import build_keyword_matchers, filter_articles, is_excluded, keyword_score
from ai_news.models import Article
from ai_news.scoring import score_articles
from conftest import make_article


# --- キーワード判定 ----------------------------------------------------------


def test_title_match_weighs_more_than_body(config):
    matchers = build_keyword_matchers({"LLM": 2.0})
    in_title = Article(title="LLMの話", url="u", source_name="s", genre_id="news")
    in_body = Article(title="ある技術の話", url="u", source_name="s", genre_id="news", summary="LLMを使う")

    title_score, _ = keyword_score(in_title, matchers, title_multiplier=2.0)
    body_score, _ = keyword_score(in_body, matchers, title_multiplier=2.0)

    assert title_score == 4.0  # 2.0 * 2.0
    assert body_score == 2.0


def test_repeated_keyword_counts_once():
    """同じ語を連呼しても加点は1回ぶん（キーワード詰め込み対策）。"""
    matchers = build_keyword_matchers({"AI": 1.0})
    article = Article(title="AI AI AI AI", url="u", source_name="s", genre_id="news")
    score, hits = keyword_score(article, matchers, title_multiplier=2.0)

    assert score == 2.0
    assert hits == ["AI"]


def test_ascii_keyword_does_not_match_inside_word():
    """「AI」が "said" や "CHAIR" の一部に誤ヒットしないこと。"""
    matchers = build_keyword_matchers({"AI": 1.0})
    article = Article(title="The chair said something", url="u", source_name="s", genre_id="news")
    score, hits = keyword_score(article, matchers, title_multiplier=2.0)

    assert score == 0.0
    assert hits == []


def test_japanese_keyword_matches_without_boundary():
    """日本語には単語境界が無いので部分一致で拾えること。"""
    matchers = build_keyword_matchers({"生成AI": 2.0})
    article = Article(title="国内企業の生成AI導入率が5割超え", url="u", source_name="s", genre_id="news")
    score, _ = keyword_score(article, matchers, title_multiplier=2.0)

    assert score == 4.0


# --- 除外 --------------------------------------------------------------------


def test_pr_articles_are_excluded(config):
    pr = make_article("［PR］AI活用セミナーのご案内", genre_id="news")
    assert is_excluded(pr, config) is True

    normal = make_article("OpenAIが新モデルを発表", genre_id="news")
    assert is_excluded(normal, config) is False


def test_news_requires_keyword_but_zenn_does_not(config):
    """ニュースは AI 関連だけに絞り、Zenn は絞らない。"""
    articles = [
        make_article("大手キャリア、通信障害の原因を公表", genre_id="news"),
        make_article("OpenAIの生成AIが新機能", genre_id="news"),
        make_article("Rustで書くCLIツール", genre_id="zenn"),  # キーワード無しでも残る
    ]
    kept = filter_articles(articles, config)
    titles = [a.title for a in kept]

    assert "大手キャリア、通信障害の原因を公表" not in titles
    assert "OpenAIの生成AIが新機能" in titles
    assert "Rustで書くCLIツール" in titles


def test_articles_outside_window_are_dropped(config):
    """ニュースのウィンドウは24時間。"""
    articles = [
        make_article("生成AIの最新動向", genre_id="news", hours_ago=2),
        make_article("生成AIの古い話", genre_id="news", hours_ago=48),
    ]
    kept = filter_articles(articles, config)
    assert [a.title for a in kept] == ["生成AIの最新動向"]


def test_article_without_date_is_kept(config):
    """日時不明でも捨てない（新しさスコアが0になるので上位には来にくい）。"""
    article = make_article("生成AIの話", genre_id="news")
    article.published_at = None
    kept = filter_articles([article], config)
    assert len(kept) == 1


# --- スコアリング -------------------------------------------------------------


def _score(articles, config):
    return score_articles(filter_articles(articles, config), config)


def test_more_likes_ranks_higher(config):
    """他条件が同じなら、いいねが多いほうが上に来る。"""
    popular = make_article("LLM記事A", genre_id="qiita", engagement=300, hours_ago=5)
    quiet = make_article("LLM記事B", genre_id="qiita", engagement=3, hours_ago=5)

    scored = _score([popular, quiet], config)
    ranked = sorted(scored, key=lambda a: a.score, reverse=True)
    assert ranked[0].title == "LLM記事A"


def test_newer_ranks_higher(config):
    """他条件が同じなら、新しいほうが上に来る。"""
    fresh = make_article("LLM記事A", genre_id="qiita", engagement=50, hours_ago=1)
    old = make_article("LLM記事B", genre_id="qiita", engagement=50, hours_ago=40)

    scored = _score([fresh, old], config)
    ranked = sorted(scored, key=lambda a: a.score, reverse=True)
    assert ranked[0].title == "LLM記事A"
    assert ranked[0].breakdown.recency > ranked[1].breakdown.recency


def test_score_stays_within_zero_to_one(config):
    """重みの合計が1.0なのでスコアも0.0〜1.0に収まる。"""
    articles = [
        make_article("生成AIとLLMとClaudeと機械学習の話", genre_id="qiita", engagement=9999, hours_ago=0.1),
        make_article("何の変哲もない記事", genre_id="qiita", engagement=0, hours_ago=47),
    ]
    for article in _score(articles, config):
        assert 0.0 <= article.score <= 1.0


def test_engagement_is_normalised_within_genre(config):
    """エンゲージメントは絶対値ではなくジャンル内の順位で効く。

    Qiita の LGTM 数と Zenn のいいね数はスケールが違うため、
    生の値で比べると片方のジャンルが不当に有利になる。
    """
    articles = [
        make_article("Q1", genre_id="qiita", engagement=1000, hours_ago=5),
        make_article("Q2", genre_id="qiita", engagement=500, hours_ago=5),
        make_article("Z1", genre_id="zenn", engagement=20, hours_ago=5),
        make_article("Z2", genre_id="zenn", engagement=10, hours_ago=5),
    ]
    scored = {a.title: a for a in _score(articles, config)}

    # 各ジャンルの首位は、絶対値が違っても同じ正規化値になる
    assert scored["Q1"].breakdown.engagement == scored["Z1"].breakdown.engagement
    assert scored["Q2"].breakdown.engagement == scored["Z2"].breakdown.engagement


def test_news_genre_ignores_engagement(config):
    """ニュースはエンゲージメント重み0なので、新しさとキーワードで決まる。"""
    articles = [
        make_article("生成AIの新展開", genre_id="news", hours_ago=1),
        make_article("生成AIの新展開その2", genre_id="news", hours_ago=20),
    ]
    scored = _score(articles, config)
    for article in scored:
        assert article.breakdown.engagement == 0.0

    ranked = sorted(scored, key=lambda a: a.score, reverse=True)
    assert ranked[0].title == "生成AIの新展開"


def test_undated_article_gets_zero_recency(config):
    article = make_article("生成AIの話", genre_id="news")
    article.published_at = None
    scored = score_articles(filter_articles([article], config), config)
    assert scored[0].breakdown.recency == 0.0
