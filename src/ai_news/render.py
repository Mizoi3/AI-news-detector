"""メール本文の生成（HTML + プレーンテキスト）。

Gmail は `<style>` ブロックを落とすことがあるため、CSS はすべてインラインで書いている。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from .config import Config
from .selector import Selection
from .util import format_date_ja, format_jst, now_utc, to_jst

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

# 1記事あたりに出すキーワードタグの最大数
MAX_KEYWORD_TAGS = 3


@dataclass
class RenderedEmail:
    subject: str
    html: str
    text: str


def _autoescape(template_name: str | None) -> bool:
    # HTML テンプレートだけエスケープする（テキスト版で &amp; になるのを防ぐ）
    return bool(template_name) and template_name.endswith(".html.j2")


def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=_autoescape,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def build_view(selection: Selection, config: Config, generated_at: datetime | None = None) -> dict:
    """テンプレートに渡す表示用データを組み立てる。"""
    generated_at = generated_at or now_utc()
    number = 0
    groups = []

    for genre, articles in selection.groups:
        items = []
        for article in articles:
            number += 1
            published = format_jst(article.published_at)
            meta_parts = [article.source_name]
            if article.published_at:
                meta_parts.append(published)
            if article.engagement_label:
                meta_parts.append(article.engagement_label)

            items.append(
                {
                    "number": number,
                    "title": article.title,
                    "url": article.url,
                    "source_name": article.source_name,
                    "published": published if article.published_at else "",
                    "summary": article.summary,
                    "engagement_label": article.engagement_label,
                    "keywords": article.keyword_hits[:MAX_KEYWORD_TAGS],
                    "meta": " ・ ".join(meta_parts),
                    "score": round(article.score, 4),
                }
            )

        groups.append(
            {
                "id": genre.id,
                "label": genre.label,
                "emoji": genre.emoji,
                "articles": items,
            }
        )

    notes: list[str] = []
    if selection.count < config.total:
        notes.append(
            f"条件に合う記事が{config.total}本に届かなかったため、今日は{selection.count}本でお届けしています。"
        )
    if selection.backfilled:
        notes.append(
            f"一部ジャンルの候補が不足したため、他ジャンルから{selection.backfilled}本を繰り上げています。"
        )

    source_count = sum(len(g.sources) for g in config.genres)

    return {
        "total": selection.count,
        "date_label": format_date_ja(generated_at),
        "source_count": source_count,
        "groups": groups,
        "notes": notes,
        "generated_at": to_jst(generated_at),
    }


def render_email(selection: Selection, config: Config, generated_at: datetime | None = None) -> RenderedEmail:
    view = build_view(selection, config, generated_at)
    env = _environment()

    return RenderedEmail(
        subject=f"【AIニュース{view['total']}選】{view['date_label']}",
        html=env.get_template("email.html.j2").render(**view),
        text=env.get_template("email.txt.j2").render(**view),
    )
