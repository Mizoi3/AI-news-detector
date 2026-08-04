"""メール本文生成の検証。"""

from __future__ import annotations

import re

from ai_news.render import render_email
from ai_news.selector import Selection, select
from ai_news.util import now_utc
from conftest import make_article


def _selection(config, zenn=3, qiita=3, news=4) -> Selection:
    articles = []
    for genre_id, count in (("zenn", zenn), ("qiita", qiita), ("news", news)):
        for i in range(count):
            article = make_article(
                f"{genre_id}の記事{i}",
                url=f"https://example.com/{genre_id}/{i}",
                genre_id=genre_id,
                summary="要約テキストです。",
            )
            article.score = 0.5 - i * 0.01
            article.canonical_url = article.url
            article.keyword_hits = ["生成AI", "LLM"]
            if genre_id != "news":
                article.engagement = 100 - i
                article.engagement_label = f"♥ {100 - i}"
            articles.append(article)
    return select(articles, config)


def test_subject_shows_count_and_date(config):
    email = render_email(_selection(config), config)
    assert re.match(r"^【AIニュース10選】\d{4}-\d{2}-\d{2}\([月火水木金土日]\)$", email.subject)


def test_subject_reflects_actual_count_when_short(config):
    email = render_email(_selection(config, zenn=2, qiita=1, news=1), config)
    assert email.subject.startswith("【AIニュース4選】")


def test_numbering_is_continuous_across_genres(config):
    email = render_email(_selection(config), config)
    numbers = [int(n) for n in re.findall(r"^(\d+)\. ", email.text, re.MULTILINE)]
    assert numbers == list(range(1, 11))


def test_html_contains_all_links_and_sections(config):
    email = render_email(_selection(config), config)

    for genre_id in ("zenn", "qiita", "news"):
        assert f"https://example.com/{genre_id}/0" in email.html
    for label in ("Zenn", "Qiita", "ニュース"):
        assert label in email.html
    # インラインCSSであること（Gmail は <style> を落とすため）
    assert "<style" not in email.html
    assert 'style="' in email.html


def test_text_version_is_not_html_escaped(config):
    """テキスト版で日本語や記号が &amp; などに化けていないこと。"""
    email = render_email(_selection(config), config)
    assert "&amp;" not in email.text
    assert "&#" not in email.text
    assert "今日のAIニュース" in email.text


def test_html_escapes_dangerous_title(config):
    selection = _selection(config, zenn=1, qiita=0, news=0)
    selection.groups[0][1][0].title = '<script>alert("x")</script>'
    email = render_email(selection, config)

    assert "<script>" not in email.html
    assert "&lt;script&gt;" in email.html


def test_note_when_below_total(config):
    email = render_email(_selection(config, zenn=2, qiita=1, news=1), config)
    assert "4本でお届け" in email.text
    assert "4本でお届け" in email.html


def test_note_when_backfilled(config):
    email = render_email(_selection(config, zenn=10, qiita=10, news=0), config)
    assert "繰り上げ" in email.text


def test_no_notes_on_a_normal_day(config):
    email = render_email(_selection(config), config)
    assert "繰り上げ" not in email.text
    assert "でお届け" not in email.text


def test_engagement_label_shown_only_where_available(config):
    email = render_email(_selection(config), config)
    assert "♥ 100" in email.text
    # ニュース記事にはエンゲージメント表示が付かない
    news_line = [line for line in email.text.splitlines() if "テストソース" in line and "♥" not in line]
    assert news_line


def test_render_is_stable_for_same_input(config):
    """同じ入力なら同じ出力（テンプレートに実行ごとの揺れが無いこと）。"""
    generated_at = now_utc()
    selection = _selection(config)
    first = render_email(selection, config, generated_at)
    second = render_email(selection, config, generated_at)

    assert first.html == second.html
    assert first.text == second.text
