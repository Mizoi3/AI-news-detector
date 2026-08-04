"""共通ユーティリティ（時刻・URL正規化・HTML除去）。"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

JST = ZoneInfo("Asia/Tokyo")

# 追跡用パラメータ。記事の同一性には関係ないので正規化時に落とす。
_TRACKING_PARAMS = re.compile(
    r"^(utm_[a-z_]+|gclid|fbclid|yclid|msclkid|ref|ref_src|source|cmpid|spm|_ga)$",
    re.IGNORECASE,
)

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_WEEKDAY_JA = ("月", "火", "水", "木", "金", "土", "日")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_jst(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(JST)


def format_jst(dt: datetime | None, fmt: str = "%m/%d %H:%M") -> str:
    jst = to_jst(dt)
    return jst.strftime(fmt) if jst else "-"


def format_date_ja(dt: datetime) -> str:
    """2026-08-04(火) の形式。メール件名で使う。"""
    jst = to_jst(dt) or dt
    return f"{jst:%Y-%m-%d}({_WEEKDAY_JA[jst.weekday()]})"


def parse_datetime(value: object) -> datetime | None:
    """フィード中の様々な日付表現を aware な UTC datetime に揃える。

    パースできなければ None を返す（呼び出し側で「日時不明」として扱う）。
    """
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        try:
            dt = date_parser.parse(value)
        except (ValueError, OverflowError, TypeError):
            return None
    else:
        return None

    # タイムゾーンが無い日付は JST とみなす（対象が日本語メディアのため）
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=JST)
    return dt.astimezone(timezone.utc)


def strip_html(text: str | None) -> str:
    """フィードの description からタグと余分な空白を落とす。"""
    if not text:
        return ""
    # <br> や </p> は空白扱いにしておかないと単語がくっつく
    text = re.sub(r"<(br|/p|/div|/li)[^>]*>", " ", text, flags=re.IGNORECASE)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def truncate(text: str, limit: int = 140) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def normalize_url(url: str) -> str:
    """重複判定用にURLを正規化する。

    - スキームは https に寄せる
    - ホスト名は小文字化し、先頭の www. を落とす
    - 追跡パラメータを除去し、残りのクエリはキー順にそろえる
    - フラグメント(#...)を落とし、末尾スラッシュを削る
    """
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()

    scheme = "https" if parts.scheme in ("http", "https", "") else parts.scheme
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]

    query = urlencode(
        sorted(
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not _TRACKING_PARAMS.match(k)
        )
    )

    path = parts.path.rstrip("/") or "/"
    return urlunsplit((scheme, netloc, path, query, ""))
