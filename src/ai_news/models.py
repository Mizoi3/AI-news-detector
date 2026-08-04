"""記事とスコアのデータ構造。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class ScoreBreakdown:
    """スコアの内訳。デバッグ表示とテストのために各項を保持する。"""

    engagement: float = 0.0
    recency: float = 0.0
    keyword: float = 0.0
    source: float = 0.0
    total: float = 0.0

    def as_dict(self) -> dict[str, float]:
        return {
            "engagement": round(self.engagement, 4),
            "recency": round(self.recency, 4),
            "keyword": round(self.keyword, 4),
            "source": round(self.source, 4),
            "total": round(self.total, 4),
        }


@dataclass
class Article:
    """1本の記事。全フェッチャーがこの形に正規化して返す。"""

    title: str
    url: str
    source_name: str
    genre_id: str
    published_at: datetime | None = None
    summary: str = ""
    author: str = ""
    # Qiita は LGTM+ストック、Zenn はいいね数。取れないソース（ニュース）は None。
    engagement: int | None = None
    # 「LGTM 12」のようにメールへ出すためのラベル
    engagement_label: str = ""
    source_weight: float = 1.0
    # 正規化済みURL（重複判定のキー）。selector が埋める。
    canonical_url: str = ""
    keyword_hits: list[str] = field(default_factory=list)
    keyword_raw: float = 0.0
    score: float = 0.0
    breakdown: ScoreBreakdown = field(default_factory=ScoreBreakdown)

    def __post_init__(self) -> None:
        self.title = (self.title or "").strip()
        self.url = (self.url or "").strip()
