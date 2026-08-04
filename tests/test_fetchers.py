"""各フィード形式のパースと、Zenn の RSS フォールバックの検証。"""

from __future__ import annotations

import json

import pytest

from ai_news.config import Genre, Http, Source
from ai_news.fetchers import fetch_source
from ai_news.fetchers.qiita import parse_qiita_items
from ai_news.fetchers.rss import parse_feed_bytes
from ai_news.fetchers.zenn import parse_zenn_json
from conftest import fixture_bytes, fixture_text


@pytest.fixture
def news_genre() -> Genre:
    return Genre(id="news", label="ニュース", quota=4, sources=[])


@pytest.fixture
def zenn_genre() -> Genre:
    return Genre(id="zenn", label="Zenn", quota=3, sources=[])


@pytest.fixture
def qiita_genre() -> Genre:
    return Genre(id="qiita", label="Qiita", quota=3, sources=[])


# --- RSS 2.0 / RDF / Atom ---------------------------------------------------


def test_parses_rss2_yahoo(news_genre):
    source = Source(name="Yahoo!ニュース IT", type="rss", url="x", weight=0.9)
    articles = parse_feed_bytes(fixture_bytes("yahoo_it.xml"), source, news_genre)

    assert len(articles) == 3
    first = articles[0]
    assert first.title == "OpenAI、新たな推論モデルを発表"
    assert first.published_at is not None
    assert first.published_at.year == 2026
    assert first.summary == "生成AIの推論性能を大きく引き上げたとしている。"
    assert first.source_weight == 0.9
    # ニュースにはエンゲージメント指標が無い
    assert first.engagement is None


def test_parses_rdf_nikkei(news_genre):
    source = Source(name="日経クロステック", type="rss", url="x")
    articles = parse_feed_bytes(fixture_bytes("nikkei_xtech.rdf"), source, news_genre)

    assert len(articles) == 2
    assert articles[0].title == "国内企業の生成AI導入率が5割超え、日経クロステック調査"
    # RDF は dc:date で日付を持つ。これを拾えていないと新しさスコアが常に 0 になる
    assert articles[0].published_at is not None


def test_parses_atom_publickey(news_genre):
    source = Source(name="Publickey", type="rss", url="x")
    articles = parse_feed_bytes(fixture_bytes("publickey.atom"), source, news_genre)

    assert len(articles) == 2
    assert articles[0].title == "Anthropic、Claude向けの新しいMCPサーバーを公開"
    assert articles[0].published_at is not None
    # summary の HTML タグが落ちていること
    assert "<p>" not in articles[0].summary
    assert "AIエージェント" in articles[0].summary


def test_skips_entries_without_link(news_genre):
    broken = """<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>リンクなし</title></item>
      <item><title>正常</title><link>https://example.com/ok</link></item>
    </channel></rss>""".encode("utf-8")
    articles = parse_feed_bytes(broken, Source(name="x", type="rss"), news_genre)
    assert [a.title for a in articles] == ["正常"]


# --- Zenn -------------------------------------------------------------------


def test_parses_zenn_json_with_likes(zenn_genre):
    source = Source(name="Zenn / AI", type="zenn", topic="ai")
    payload = json.loads(fixture_text("zenn_topic.json"))
    articles = parse_zenn_json(payload, source, zenn_genre)

    assert len(articles) == 3
    first = articles[0]
    assert first.title == "Claude Code で社内ドキュメントRAGを作った話"
    # path から絶対URLが組み立てられていること
    assert first.url == "https://zenn.dev/mizoi/articles/claude-code-rag"
    # JSON 経路の価値はここ: いいね数が取れる
    assert first.engagement == 128
    assert first.engagement_label == "♥ 128"
    assert first.author == "みぞい"


def test_parses_zenn_rss(zenn_genre):
    source = Source(name="Zenn / AI", type="zenn", topic="ai")
    articles = parse_feed_bytes(fixture_bytes("zenn_topic.rss"), source, zenn_genre)

    assert len(articles) == 2
    assert articles[0].url == "https://zenn.dev/mizoi/articles/claude-code-rag"
    # RSS 経路ではいいね数が取れない
    assert articles[0].engagement is None


def test_zenn_falls_back_to_rss_when_json_fails(monkeypatch, zenn_genre):
    """JSON API が壊れても RSS で記事が取れること。"""
    from ai_news.fetchers import zenn as zenn_module

    def fail_json(*_args, **_kwargs):
        raise RuntimeError("500 Server Error")

    class FakeResponse:
        content = fixture_bytes("zenn_topic.rss")

    monkeypatch.setattr(zenn_module, "_fetch_json", fail_json)
    monkeypatch.setattr(zenn_module, "get", lambda *a, **k: FakeResponse())

    source = Source(name="Zenn / AI", type="zenn", topic="ai")
    articles = zenn_module.fetch_zenn(source, zenn_genre, Http())

    assert len(articles) == 2
    assert articles[0].title == "Claude Code で社内ドキュメントRAGを作った話"


def test_zenn_falls_back_when_json_is_empty(monkeypatch, zenn_genre):
    """JSON が 200 でも 0 件なら RSS を試す（仕様変更で空配列が返る場合への備え）。"""
    from ai_news.fetchers import zenn as zenn_module

    class FakeResponse:
        content = fixture_bytes("zenn_topic.rss")

    monkeypatch.setattr(zenn_module, "_fetch_json", lambda *a, **k: [])
    monkeypatch.setattr(zenn_module, "get", lambda *a, **k: FakeResponse())

    articles = zenn_module.fetch_zenn(Source(name="z", type="zenn", topic="ai"), zenn_genre, Http())
    assert len(articles) == 2


# --- Qiita ------------------------------------------------------------------


def test_parses_qiita_items(qiita_genre):
    source = Source(name="Qiita / AI", type="qiita", tag="AI")
    items = json.loads(fixture_text("qiita_items.json"))
    articles = parse_qiita_items(items, source, qiita_genre)

    assert len(articles) == 3
    first = articles[0]
    assert first.title == "ChatGPTのFunction Callingを型安全に扱う"
    # LGTM とストックの合計を人気度とする
    assert first.engagement == 210 + 88
    assert first.engagement_label == "LGTM 210 · ストック 88"
    # 本文は Markdown のまま来るので、要約として短く整形されていること
    assert len(first.summary) <= 161
    assert first.author == "example"


# --- 失敗の握りつぶし --------------------------------------------------------


def test_fetch_source_swallows_errors(monkeypatch, news_genre):
    """1ソースが落ちても例外を投げず空リストを返すこと（他ソースを守るため）。"""
    from ai_news import fetchers

    def boom(*_args, **_kwargs):
        raise ConnectionError("接続できません")

    monkeypatch.setitem(fetchers._FETCHERS, "rss", boom)
    result = fetch_source(Source(name="落ちるソース", type="rss", url="x"), news_genre, Http())
    assert result == []


def test_fetch_source_ignores_unknown_type(news_genre):
    result = fetch_source(Source(name="謎", type="unknown"), news_genre, Http())
    assert result == []
