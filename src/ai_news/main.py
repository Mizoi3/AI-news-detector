"""エントリポイント。

    python -m ai_news.main                    収集 -> 選定 -> メール送信
    python -m ai_news.main --dry-run          送信せず結果を標準出力に表示
    python -m ai_news.main --dry-run -o p.html  HTML をファイルに書き出す
    python -m ai_news.main --no-history       送信済み履歴を無視（デバッグ用）
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import Config, load_config
from .fetchers import fetch_all
from .filtering import filter_articles
from .history import SentHistory
from .render import RenderedEmail, render_email
from .scoring import score_articles
from .selector import Selection, dedupe, exclude_sent, select

log = logging.getLogger("ai_news")

REPO_ROOT = Path(__file__).resolve().parents[2]


def build_digest(config: Config, use_history: bool = True) -> tuple[Selection, SentHistory | None]:
    """収集からセレクションまでを実行する。

    重複排除と既送信除外をスコアリングより前に済ませるのがポイント。
    エンゲージメントの順位パーセンタイルを、実際に選ばれうる候補だけで計算するため。
    """
    articles = fetch_all(config.genres, config.http)
    log.info("収集: %d件", len(articles))

    articles = filter_articles(articles, config)
    log.info("絞り込み後: %d件", len(articles))

    articles = dedupe(articles)
    log.info("重複排除後: %d件", len(articles))

    history: SentHistory | None = None
    if use_history:
        history_path = REPO_ROOT / config.history.path
        history = SentHistory.load(history_path, config.history.retention_days)
        before = len(articles)
        articles = exclude_sent(articles, history.urls)
        log.info("送信済み除外: %d件 -> %d件", before, len(articles))

    articles = score_articles(articles, config)
    selection = select(articles, config)

    breakdown = ", ".join(f"{genre.label} {len(items)}本" for genre, items in selection.groups)
    log.info("選定: 合計%d本 (%s)", selection.count, breakdown or "なし")

    return selection, history


def _print_preview(email: RenderedEmail, selection: Selection) -> None:
    print(f"Subject: {email.subject}")
    print(email.text)
    print("-" * 50)
    print("スコア内訳:")
    for genre, articles in selection.groups:
        for article in articles:
            parts = article.breakdown.as_dict()
            print(
                f"  [{genre.label}] {parts['total']:.3f}"
                f" (人気 {parts['engagement']:.3f} / 新しさ {parts['recency']:.3f}"
                f" / キーワード {parts['keyword']:.3f} / 情報源 {parts['source']:.3f})"
                f"  {article.title[:40]}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AIニュースを10本選んでメールで送る")
    parser.add_argument("--config", help="設定ファイルのパス (既定: config/sources.yaml)")
    parser.add_argument("--dry-run", action="store_true", help="メールを送らず結果を表示する")
    parser.add_argument("-o", "--output", help="HTML をこのパスに書き出す")
    parser.add_argument("--no-history", action="store_true", help="送信済み履歴を無視する")
    parser.add_argument("-v", "--verbose", action="store_true", help="デバッグログを出す")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stdout,
    )

    config = load_config(args.config)
    selection, history = build_digest(config, use_history=not args.no_history)

    if selection.count == 0:
        # 全ソースが同時に空になるのは、まず設定かフィード側の異常
        log.error(
            "配信できる記事が1本もありません。フィードURLかネットワークを確認してください。"
        )
        return 1

    email = render_email(selection, config)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(email.html, encoding="utf-8")
        log.info("HTML を書き出しました: %s", output_path)

    if args.dry_run:
        _print_preview(email, selection)
        log.info("ドライラン: メールは送信していません")
        return 0

    from .mailer import send  # 送信時だけ import（ドライランでは認証情報が不要）

    send(email)

    if history is not None:
        history.add(selection.articles)
        history.save()
        log.info("履歴を更新しました: %s", history.path)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
