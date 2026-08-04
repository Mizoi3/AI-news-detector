"""重複排除とジャンル枠での選定。

処理の順番には理由がある:
  1. 重複排除 → 2. 送信済み除外 → 3. スコアリング → 4. 選定
スコアリングをこの位置に置くのは、エンゲージメントの順位パーセンタイルを
「実際に選ばれる候補だけ」で計算するため。重複や既送信を含めたまま順位を出すと
分母が水増しされて順位が歪む。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import Config, Genre
from .models import Article
from .util import normalize_url


@dataclass
class Selection:
    """選定結果。ジャンル順にまとめた記事と、内訳の統計。"""

    groups: list[tuple[Genre, list[Article]]] = field(default_factory=list)
    backfilled: int = 0

    @property
    def articles(self) -> list[Article]:
        return [a for _, items in self.groups for a in items]

    @property
    def count(self) -> int:
        return len(self.articles)


def _duplicate_rank(article: Article) -> tuple:
    """同一URLが複数ソースから来たとき、どれを残すかの優先順位。

    いいね数が取れている版 > ソース重みが高い版 > 要約がある版。
    """
    return (
        article.engagement if article.engagement is not None else -1,
        article.source_weight,
        len(article.summary),
    )


def dedupe(articles: list[Article]) -> list[Article]:
    """正規化URLで重複を排除する（複数トピックに載った記事は1本にまとめる）。"""
    best: dict[str, Article] = {}

    for article in articles:
        canonical = normalize_url(article.url)
        article.canonical_url = canonical
        if not canonical:
            continue

        current = best.get(canonical)
        if current is None or _duplicate_rank(article) > _duplicate_rank(current):
            best[canonical] = article

    return list(best.values())


def exclude_sent(articles: list[Article], sent_urls: set[str]) -> list[Article]:
    """過去に送った記事を除く。"""
    if not sent_urls:
        return articles
    return [a for a in articles if (a.canonical_url or normalize_url(a.url)) not in sent_urls]


def select(articles: list[Article], config: Config) -> Selection:
    """ジャンル枠で選び、枠が埋まらなければ他ジャンルの次点で合計本数まで補充する。"""
    by_genre: dict[str, list[Article]] = {g.id: [] for g in config.genres}
    for article in articles:
        if article.genre_id in by_genre:
            by_genre[article.genre_id].append(article)

    for items in by_genre.values():
        items.sort(key=lambda a: a.score, reverse=True)

    chosen: dict[str, list[Article]] = {}
    leftovers: list[Article] = []

    for genre in config.genres:
        items = by_genre[genre.id]
        chosen[genre.id] = items[: genre.quota]
        leftovers.extend(items[genre.quota :])

    selected_count = sum(len(v) for v in chosen.values())
    backfilled = 0

    # 枠を埋められなかったぶんを、他ジャンルの次点で補う。
    # ジャンル間で重みが異なるためスコアは厳密には同一尺度ではないが、
    # 「合計10本を届ける」ことを優先する。
    if selected_count < config.total and leftovers:
        leftovers.sort(key=lambda a: a.score, reverse=True)
        for article in leftovers:
            if selected_count >= config.total:
                break
            chosen[article.genre_id].append(article)
            selected_count += 1
            backfilled += 1

        for genre in config.genres:
            chosen[genre.id].sort(key=lambda a: a.score, reverse=True)

    groups = [(genre, chosen[genre.id]) for genre in config.genres if chosen[genre.id]]
    return Selection(groups=groups, backfilled=backfilled)
