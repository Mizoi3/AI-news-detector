"""スコアリング。

    score = w.engagement * エンゲージメント順位パーセンタイル
          + w.recency    * 経過時間の指数減衰
          + w.keyword    * キーワード適合度
          + w.source     * 情報源の重み

各項は 0.0〜1.0 に正規化してあるので、重みの合計を 1.0 にしておけば
score も 0.0〜1.0 に収まる。

エンゲージメントを「絶対値」ではなく「ジャンル内での順位」で測るのが要点。
Qiita の LGTM 数と Zenn のいいね数はスケールが違うし、日によって全体の伸びも違うが、
順位に直せばその差を気にせず比較できる（外れ値にも強い）。
選定はジャンル枠ごとに行うので、正規化もジャンル内で閉じていれば十分。
"""

from __future__ import annotations

from collections import defaultdict

from .config import Config
from .models import Article, ScoreBreakdown
from .util import now_utc


def _engagement_percentiles(articles: list[Article]) -> dict[int, float]:
    """記事の id() -> エンゲージメント順位パーセンタイル(0.0〜1.0)。

    同値は中間順位で扱う。エンゲージメントが取れない記事（ニュース）は 0.0。
    """
    values = [a.engagement for a in articles if a.engagement is not None]
    if not values:
        return {}

    n = len(values)
    scores: dict[int, float] = {}
    for article in articles:
        if article.engagement is None:
            scores[id(article)] = 0.0
            continue
        lower = sum(1 for v in values if v < article.engagement)
        equal = sum(1 for v in values if v == article.engagement)
        scores[id(article)] = (lower + 0.5 * equal) / n

    return scores


def _recency(article: Article, half_life_hours: float) -> float:
    """新しいほど 1.0 に近づく指数減衰。日時不明は 0.0。"""
    if article.published_at is None:
        return 0.0
    if half_life_hours <= 0:
        return 1.0

    elapsed_hours = (now_utc() - article.published_at).total_seconds() / 3600.0
    if elapsed_hours <= 0:  # 未来日時のフィードは「今」扱い
        return 1.0
    return 0.5 ** (elapsed_hours / half_life_hours)


def score_articles(articles: list[Article], config: Config) -> list[Article]:
    """全記事にスコアを書き込んで返す（ジャンルごとに正規化）。"""
    by_genre: dict[str, list[Article]] = defaultdict(list)
    for article in articles:
        by_genre[article.genre_id].append(article)

    genres = {g.id: g for g in config.genres}
    saturation = max(config.scoring.keyword_saturation, 1e-9)
    half_life = config.scoring.recency_half_life_hours

    for genre_id, group in by_genre.items():
        genre = genres.get(genre_id)
        if genre is None:
            continue

        weights = config.weights_for(genre)
        percentiles = _engagement_percentiles(group)

        for article in group:
            engagement = percentiles.get(id(article), 0.0)
            recency = _recency(article, half_life)
            keyword = min(article.keyword_raw / saturation, 1.0)
            source = min(max(article.source_weight, 0.0), 1.0)

            breakdown = ScoreBreakdown(
                engagement=weights.get("engagement", 0.0) * engagement,
                recency=weights.get("recency", 0.0) * recency,
                keyword=weights.get("keyword", 0.0) * keyword,
                source=weights.get("source", 0.0) * source,
            )
            breakdown.total = (
                breakdown.engagement + breakdown.recency + breakdown.keyword + breakdown.source
            )

            article.breakdown = breakdown
            article.score = breakdown.total

    return articles
