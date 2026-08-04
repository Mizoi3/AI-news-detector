# AI-news-detector

毎朝、Zenn・Qiita・ニュースサイト(Yahoo!ニュース / 日経クロステック / ITmedia AI+ / Publickey / CNET Japan)から
AI関連の記事を集め、**おすすめ10本（Zenn 3 / Qiita 3 / ニュース 4）**をスコアリングで選んで
**メールで届ける**ツールです。GitHub Actions 上で毎日 07:00 JST に自動実行されます。

LLM は使わず、いいね数・新しさ・キーワード適合度による**ルールベースのスコアリング**で選定します
（APIキー不要・完全無料で動きます）。

## セットアップ

### 1. Gmail のアプリパスワードを発行する

通常のGmailログインパスワードは SMTP 送信に使えません。以下の手順でアプリパスワードを発行してください。

1. 送信元にしたい Google アカウントで [2段階認証を有効化](https://myaccount.google.com/signinoptions/two-step-verification)
2. [https://myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) を開く
3. アプリ名を適当に入力（例: `ai-news-detector`）して生成
4. 表示された16桁のパスワードをコピー（スペースが入っていても後で自動的に除去されます）

### 2. リポジトリに Secrets を設定する

`Settings` → `Secrets and variables` → `Actions` → `New repository secret` から以下を登録してください。

| 名前 | 必須 | 内容 |
|---|---|---|
| `GMAIL_ADDRESS` | ✅ | 送信元Gmailアドレス |
| `GMAIL_APP_PASSWORD` | ✅ | 手順1で発行したアプリパスワード |
| `MAIL_TO` | ✅ | 宛先メールアドレス。カンマ区切りで複数指定可 |
| `QIITA_TOKEN` | 任意 | 設定すると Qiita API のレート制限が 60→1000 req/h に緩和されます（[発行方法](https://qiita.com/settings/applications)、スコープは `read_qiita` で十分） |

### 3. 動作確認

`Actions` タブ → `Daily AI News Digest` → `Run workflow` から手動実行できます。

- `dry_run: true`（既定）→ メールは送らず、生成したHTMLを Artifact としてアップロードします。まずはこれで見た目を確認してください
- `dry_run: false` → 実際にメールを送信します

初回は実フィードの形式変化などで一部ソースが取れないことがあります。その場合はログを見て
`config/sources.yaml` のURLを調整してください（後述）。1つのソースが失敗しても他は止まりません。

以降は毎日 07:00 JST に自動配信されます（GitHub Actions の schedule は混雑時に数分〜数十分遅延することがあります）。

## ローカルでの実行

```bash
pip install -r requirements.txt

# メールを送らずに内容を標準出力で確認
python -m ai_news.main --dry-run

# HTMLをファイルに書き出してブラウザで確認
python -m ai_news.main --dry-run --output preview.html

# 実際に送信する場合は環境変数を設定してから
export GMAIL_ADDRESS=you@gmail.com
export GMAIL_APP_PASSWORD=xxxxxxxxxxxxxxxx
export MAIL_TO=you@gmail.com
python -m ai_news.main
```

`.env.example` に必要な環境変数の一覧があります。

## カスタマイズ

チューニングは基本的に `config/sources.yaml` を編集するだけで完結します（コード変更不要）。

- **配信本数を変えたい** → 各ジャンルの `quota`（合計は `total` と一致させてください）
- **情報源を足したい/減らしたい** → 各ジャンルの `sources`
- **選定の好みを変えたい** → `scoring.weights`（人気度・新しさ・キーワード・情報源の重み）
- **拾うキーワードを変えたい** → `keywords`

設定ファイルの各項目にはコメントで説明を書いています。

## テスト

ネットワークに一切アクセスしない、フィクスチャベースのオフラインテストです。

```bash
pip install -r requirements.txt pytest
pytest -v
```

パース・スコアリング・重複排除・ジャンル枠選定・バックフィル・メール描画などを検証しています。
実フィードとの疎通確認は GitHub Actions の `workflow_dispatch`（`dry_run: true`）で行ってください。

## 仕組み

```
収集 (Zenn / Qiita / RSS)
  → AIキーワードで絞り込み（ニュース系のみ。Zenn/Qiitaは元々AIトピックなので素通し）
  → URL正規化で重複排除
  → 送信済み履歴 (state/sent_history.json) と突き合わせて既送信を除外
  → スコアリング（人気度・新しさ・キーワード適合度・情報源の重み）
  → ジャンル枠 (Zenn3 / Qiita3 / ニュース4) で選定
    → 枠が埋まらないジャンルがあれば、他ジャンルの次点で合計10本まで繰り上げ
  → HTML/テキストメールを生成してGmail SMTPで送信
  → 送信した記事を履歴に記録してコミット
```

- Zenn は非公式JSON API（いいね数が取れる）を優先し、失敗時は公式RSSに自動フォールバックします
- Qiita は公式API v2で LGTM数・ストック数を取得します
- ニュース系はRSSのみのため人気度指標が無く、新しさとキーワード適合度で選定します
