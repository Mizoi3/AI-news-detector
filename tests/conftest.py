"""テスト共通のヘルパー。

ネットワークには一切アクセスしない。実レスポンスを模したフィクスチャを
パーサに直接食わせることで、フィード側の都合に左右されずにロジックを検証する。
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from ai_news.config import Config, Exclude, Genre, History, Http, Scoring, Source
from ai_news.models import Article
from ai_news.util import now_utc

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_article(
    title: str = "テスト記事",
    *,
    url: str | None = None,
    genre_id: str = "zenn",
    hours_ago: float = 1.0,
    engagement: int | None = None,
    summary: str = "",
    source_name: str = "テストソース",
    source_weight: float = 1.0,
) -> Article:
    """相対時刻で記事を作る。

    フィクスチャの固定日付に依存すると時間が経つほどテストが壊れるので、
    ロジックのテストでは常に「今から N 時間前」で作る。
    """
    return Article(
        title=title,
        url=url or f"https://example.com/{abs(hash(title))}",
        source_name=source_name,
        genre_id=genre_id,
        published_at=now_utc() - timedelta(hours=hours_ago),
        summary=summary,
        engagement=engagement,
        source_weight=source_weight,
    )


@pytest.fixture
def config() -> Config:
    """本番の config/sources.yaml と同じ形をした、小さめのテスト用設定。"""
    return Config(
        total=10,
        genres=[
            Genre(
                id="zenn",
                label="Zenn",
                emoji="📘",
                quota=3,
                window_hours=48,
                require_keyword=False,
                sources=[Source(name="Zenn / AI", type="zenn", topic="ai", weight=1.0)],
            ),
            Genre(
                id="qiita",
                label="Qiita",
                emoji="🟢",
                quota=3,
                window_hours=48,
                require_keyword=False,
                sources=[Source(name="Qiita / AI", type="qiita", tag="AI", weight=1.0)],
            ),
            Genre(
                id="news",
                label="ニュース",
                emoji="📰",
                quota=4,
                window_hours=24,
                require_keyword=True,
                weights={"engagement": 0.0, "recency": 0.5, "keyword": 0.4, "source": 0.1},
                sources=[
                    Source(name="Yahoo!ニュース IT", type="rss", url="https://example.com/y", weight=0.9)
                ],
            ),
        ],
        scoring=Scoring(
            weights={"engagement": 0.35, "recency": 0.25, "keyword": 0.25, "source": 0.15},
            recency_half_life_hours=12.0,
            title_match_multiplier=2.0,
            keyword_saturation=4.0,
        ),
        keywords={"生成AI": 2.0, "LLM": 2.0, "Claude": 1.8, "AI": 1.0, "機械学習": 1.4},
        exclude=Exclude(title_contains=["［PR］", "【PR】"], domains=[]),
        history=History(path="state/sent_history.json", retention_days=30),
        http=Http(timeout_seconds=20, user_agent="test", max_items_per_source=50),
    )
