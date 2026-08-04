# state/

`sent_history.json` は「過去に送信した記事のURL」を記録するファイルです。
GitHub Actions が毎回の実行後に自動でコミットします。手動で編集する必要はありません。

- 保持期間は `config/sources.yaml` の `history.retention_days`（既定30日）
- このファイルを削除しても壊れません。次回実行時に空の状態から再作成されます
  （ただし直近30日分の記事が再送される可能性があります）
