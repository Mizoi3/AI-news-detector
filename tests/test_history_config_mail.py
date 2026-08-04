"""履歴の永続化・実設定ファイルの妥当性・メール組み立ての検証。"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from ai_news.config import DEFAULT_CONFIG_PATH, load_config
from ai_news.history import SentHistory
from ai_news.mailer import MailConfigError, MailSettings, build_message
from ai_news.render import RenderedEmail
from ai_news.util import now_utc
from conftest import make_article


# --- 履歴 --------------------------------------------------------------------


def test_history_roundtrip(tmp_path):
    path = tmp_path / "sent.json"
    history = SentHistory.load(path)
    assert history.urls == set()

    article = make_article("記事", url="https://example.com/a")
    article.canonical_url = "https://example.com/a"
    history.add([article])
    history.save()

    reloaded = SentHistory.load(path)
    assert reloaded.urls == {"https://example.com/a"}


def test_history_prunes_old_entries(tmp_path):
    path = tmp_path / "sent.json"
    old = (now_utc() - timedelta(days=45)).isoformat()
    recent = (now_utc() - timedelta(days=2)).isoformat()
    path.write_text(
        json.dumps({"entries": {"https://example.com/old": old, "https://example.com/new": recent}}),
        encoding="utf-8",
    )

    history = SentHistory.load(path, retention_days=30)
    assert history.urls == {"https://example.com/new"}


def test_corrupt_history_does_not_break_run(tmp_path):
    """履歴が壊れていても配信は続ける（最悪、記事が一度重複するだけ）。"""
    path = tmp_path / "sent.json"
    path.write_text("{ これはJSONではない", encoding="utf-8")

    history = SentHistory.load(path)
    assert history.urls == set()


def test_history_creates_parent_directory(tmp_path):
    path = tmp_path / "state" / "sent.json"
    history = SentHistory.load(path)
    history.add([make_article("記事", url="https://example.com/a")])
    history.save()
    assert path.exists()


# --- 実際の設定ファイル --------------------------------------------------------


def test_real_config_file_parses():
    config = load_config(DEFAULT_CONFIG_PATH)

    assert config.total == 10
    assert [g.id for g in config.genres] == ["zenn", "qiita", "news"]
    assert config.keywords
    assert all(g.sources for g in config.genres)


def test_real_config_quotas_match_total():
    """quota の合計が total と一致していないと、毎回バックフィルが走ってしまう。"""
    config = load_config(DEFAULT_CONFIG_PATH)
    assert sum(g.quota for g in config.genres) == config.total


def test_real_config_genre_split_is_3_3_4():
    config = load_config(DEFAULT_CONFIG_PATH)
    quotas = {g.id: g.quota for g in config.genres}
    assert quotas == {"zenn": 3, "qiita": 3, "news": 4}


def test_news_genre_requires_keyword_filtering():
    """一般ITフィードが混ざるニュースだけは AI 記事に絞り込む設定になっていること。"""
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.genre("news").require_keyword is True
    assert config.genre("zenn").require_keyword is False


def test_news_weights_ignore_engagement():
    config = load_config(DEFAULT_CONFIG_PATH)
    weights = config.weights_for(config.genre("news"))
    assert weights["engagement"] == 0.0
    assert pytest.approx(sum(weights.values())) == 1.0


def test_default_weights_sum_to_one():
    config = load_config(DEFAULT_CONFIG_PATH)
    assert pytest.approx(sum(config.scoring.weights.values())) == 1.0


# --- メール ------------------------------------------------------------------


def test_mail_settings_requires_credentials(monkeypatch):
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)

    with pytest.raises(MailConfigError) as exc:
        MailSettings.from_env()
    assert "GMAIL_ADDRESS" in str(exc.value)


def test_mail_settings_strips_spaces_from_app_password(monkeypatch):
    """アプリパスワードは画面上4桁ずつ区切って表示されるので、空白を除去する。"""
    monkeypatch.setenv("GMAIL_ADDRESS", "me@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.delenv("MAIL_TO", raising=False)

    settings = MailSettings.from_env()
    assert settings.app_password == "abcdefghijklmnop"
    # MAIL_TO 未設定なら自分宛
    assert settings.recipients == ["me@gmail.com"]


def test_mail_settings_supports_multiple_recipients(monkeypatch):
    monkeypatch.setenv("GMAIL_ADDRESS", "me@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "pw")
    monkeypatch.setenv("MAIL_TO", "a@example.com, b@example.com")

    assert MailSettings.from_env().recipients == ["a@example.com", "b@example.com"]


def test_message_has_both_text_and_html_parts():
    settings = MailSettings(address="me@gmail.com", app_password="pw", recipients=["you@example.com"])
    email = RenderedEmail(subject="件名", html="<p>本文</p>", text="本文")

    message = build_message(email, settings)
    types = [part.get_content_type() for part in message.walk()]

    assert message["Subject"] == "件名"
    assert "multipart/alternative" in types
    assert "text/plain" in types
    assert "text/html" in types
