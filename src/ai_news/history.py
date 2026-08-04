"""送信済み記事の履歴。

同じ記事が翌日も上位に来ることは普通にあるので、一度送った記事は覚えておいて除外する。
GitHub Actions が実行のたびにこのファイルをリポジトリへコミットするため、
ランナーが使い捨てでも履歴は残る。
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path

from .models import Article
from .util import now_utc, parse_datetime

log = logging.getLogger(__name__)


class SentHistory:
    """{正規化URL: 送信日時} の永続化。"""

    def __init__(self, path: Path, retention_days: int = 30) -> None:
        self.path = Path(path)
        self.retention_days = retention_days
        self.entries: dict[str, str] = {}

    @classmethod
    def load(cls, path: str | Path, retention_days: int = 30) -> "SentHistory":
        history = cls(Path(path), retention_days)
        if not history.path.exists():
            return history

        try:
            raw = json.loads(history.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            # 履歴が壊れていても配信自体は続ける（最悪、同じ記事が一度重複するだけ）
            log.warning("履歴の読み込みに失敗したため空として扱います: %s", exc)
            return history

        entries = raw.get("entries") if isinstance(raw, dict) else None
        if isinstance(entries, dict):
            history.entries = {str(k): str(v) for k, v in entries.items()}

        history.prune()
        return history

    def prune(self) -> None:
        """保持期間を過ぎたエントリを捨てる。"""
        cutoff = now_utc() - timedelta(days=self.retention_days)
        kept: dict[str, str] = {}
        for url, sent_at in self.entries.items():
            parsed = parse_datetime(sent_at)
            if parsed is None or parsed >= cutoff:
                kept[url] = sent_at
        self.entries = kept

    @property
    def urls(self) -> set[str]:
        return set(self.entries)

    def add(self, articles: list[Article]) -> None:
        timestamp = now_utc().isoformat()
        for article in articles:
            url = article.canonical_url or article.url
            if url:
                self.entries[url] = timestamp

    def save(self) -> None:
        self.prune()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": now_utc().isoformat(),
            "retention_days": self.retention_days,
            "entries": self.entries,
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
