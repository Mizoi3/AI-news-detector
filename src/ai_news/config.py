"""config/sources.yaml の読み込み。

設定はすべてこのモジュール経由で参照する。YAML に無いキーはここのデフォルトが効くので、
設定ファイルを一部だけ書いた状態でも動く。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"

_DEFAULT_WEIGHTS: dict[str, float] = {
    "engagement": 0.35,
    "recency": 0.25,
    "keyword": 0.25,
    "source": 0.15,
}


@dataclass
class Source:
    name: str
    type: str  # "rss" | "zenn" | "qiita"
    weight: float = 1.0
    url: str = ""
    topic: str = ""
    tag: str = ""


@dataclass
class Genre:
    id: str
    label: str
    quota: int
    sources: list[Source]
    emoji: str = ""
    window_hours: int = 24
    require_keyword: bool = False
    # ジャンル固有の重み上書き（未指定なら scoring.weights を使う）
    weights: dict[str, float] | None = None


@dataclass
class Scoring:
    weights: dict[str, float] = field(default_factory=lambda: dict(_DEFAULT_WEIGHTS))
    recency_half_life_hours: float = 12.0
    title_match_multiplier: float = 2.0
    keyword_saturation: float = 4.0


@dataclass
class Exclude:
    title_contains: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)


@dataclass
class History:
    path: str = "state/sent_history.json"
    retention_days: int = 30


@dataclass
class Http:
    timeout_seconds: int = 20
    user_agent: str = "AI-news-detector/1.0"
    max_items_per_source: int = 50


@dataclass
class Config:
    total: int
    genres: list[Genre]
    scoring: Scoring
    keywords: dict[str, float]
    exclude: Exclude
    history: History
    http: Http

    def genre(self, genre_id: str) -> Genre | None:
        return next((g for g in self.genres if g.id == genre_id), None)

    def weights_for(self, genre: Genre) -> dict[str, float]:
        """ジャンル固有の重みを既定値に重ねて返す。"""
        merged = dict(self.scoring.weights)
        if genre.weights:
            merged.update(genre.weights)
        return merged


def _parse_source(raw: dict[str, Any]) -> Source:
    return Source(
        name=str(raw.get("name") or raw.get("url") or raw.get("topic") or raw.get("tag") or "unknown"),
        type=str(raw.get("type", "rss")),
        weight=float(raw.get("weight", 1.0)),
        url=str(raw.get("url", "")),
        topic=str(raw.get("topic", "")),
        tag=str(raw.get("tag", "")),
    )


def _parse_genre(raw: dict[str, Any]) -> Genre:
    genre_id = str(raw["id"])
    return Genre(
        id=genre_id,
        label=str(raw.get("label", genre_id)),
        emoji=str(raw.get("emoji", "")),
        quota=int(raw.get("quota", 0)),
        window_hours=int(raw.get("window_hours", 24)),
        require_keyword=bool(raw.get("require_keyword", False)),
        weights={k: float(v) for k, v in (raw.get("weights") or {}).items()} or None,
        sources=[_parse_source(s) for s in raw.get("sources", [])],
    )


def load_config(path: str | Path | None = None) -> Config:
    """YAML を読み込んで Config を返す。"""
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    with open(config_path, encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    genres = [_parse_genre(g) for g in raw.get("genres", [])]

    scoring_raw = raw.get("scoring") or {}
    weights = dict(_DEFAULT_WEIGHTS)
    weights.update({k: float(v) for k, v in (scoring_raw.get("weights") or {}).items()})
    scoring = Scoring(
        weights=weights,
        recency_half_life_hours=float(scoring_raw.get("recency_half_life_hours", 12.0)),
        title_match_multiplier=float(scoring_raw.get("title_match_multiplier", 2.0)),
        keyword_saturation=float(scoring_raw.get("keyword_saturation", 4.0)),
    )

    exclude_raw = raw.get("exclude") or {}
    history_raw = raw.get("history") or {}
    http_raw = raw.get("http") or {}

    total = int(raw.get("total") or sum(g.quota for g in genres) or 10)

    return Config(
        total=total,
        genres=genres,
        scoring=scoring,
        keywords={str(k): float(v) for k, v in (raw.get("keywords") or {}).items()},
        exclude=Exclude(
            title_contains=[str(s) for s in exclude_raw.get("title_contains", [])],
            domains=[str(s) for s in exclude_raw.get("domains", [])],
        ),
        history=History(
            path=str(history_raw.get("path", "state/sent_history.json")),
            retention_days=int(history_raw.get("retention_days", 30)),
        ),
        http=Http(
            timeout_seconds=int(http_raw.get("timeout_seconds", 20)),
            user_agent=str(http_raw.get("user_agent", "AI-news-detector/1.0")),
            max_items_per_source=int(http_raw.get("max_items_per_source", 50)),
        ),
    )
